"""Single-pass speech segmentation and local English recognition."""

import asyncio
import re
import unicodedata
from collections import deque

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.transcribe import Segment
from faster_whisper.vad import get_vad_model

from app.core.settings import settings
from app.services.audio import SAMPLES

FRAME_MS = SAMPLES // 16
MEDICAL_PROMPT = (
    "An English conversation between a doctor and a patient. Symptoms, medical history, allergies, "
    "medications, multivitamins, blood pressure, oxygen saturation, "
    "complete blood count, HbA1c, lipid profile, thyroid function, test results. "
    "Contractions: don't, doesn't, isn't, haven't."
)


def samples(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768


def meaningful(text: str) -> bool:
    folded = unicodedata.normalize("NFKC", text).casefold()
    letters = [c for c in folded if c.isalpha()]
    if not letters and not any(c.isdecimal() for c in folded):
        return False
    if sum("LATIN" not in unicodedata.name(c, "") for c in letters) > len(letters) / 2:
        return False
    # Numeric runs can be legitimate measurements or quantities.
    if re.search(r"([^\W\d_])\1{4,}", folded):
        return False
    tokens = re.findall(r"[^\W_]+", folded)
    if len(tokens) >= 10 and len(set(tokens)) / len(tokens) <= 0.25:
        return False
    for width in range(1, min(8, len(tokens) // 4) + 1):
        for i in range(len(tokens) - 4 * width + 1):
            if tokens[i : i + 4 * width] == tokens[i : i + width] * 4:
                return False
    return True


def reliable(part: Segment) -> bool:
    # English-only decoding can transliterate speech into many low-scoring subwords.
    words = part.text.split()
    if (
        len(words) >= 5
        and len(part.tokens) >= 3 * len(words)
        and part.avg_logprob < -0.8
        and not any(c.isdecimal() for c in part.text)
    ):
        return False
    token_rate = len(part.tokens) / max(1.0, part.end - part.start)
    signals = (
        part.avg_logprob < settings.whisper_log_prob_threshold,
        part.no_speech_prob > settings.whisper_no_speech_threshold,
        part.compression_ratio > settings.whisper_compression_ratio_threshold,
        token_rate > settings.whisper_max_tokens_per_second,
    )
    return sum(signals) < 2


class Recognizer:
    def __init__(self) -> None:
        get_vad_model()
        self.model = WhisperModel(
            settings.whisper_model_size,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
            cpu_threads=settings.whisper_cpu_threads,
            num_workers=settings.whisper_num_workers,
        )

    async def transcribe(self, audio: bytes, sample_rate: int = 16000) -> str:
        if sample_rate != 16000:
            raise ValueError("Expected 16 kHz audio")
        return await asyncio.to_thread(self._decode, audio)

    def _decode(self, audio: bytes) -> str:
        signal = samples(audio)
        # Only boost VAD-confirmed quiet speech. Cap gain and preserve headroom.
        rms = float(np.std(signal))
        if rms == 0:
            return ""
        if rms < 0.01:
            signal *= max(1, min(4, 0.02 / rms, 0.95 / float(np.max(np.abs(signal)))))
        parts, _ = self.model.transcribe(
            signal,
            task="transcribe",
            initial_prompt=MEDICAL_PROMPT if settings.whisper_medical_prompt else None,
            language=settings.whisper_language,
            beam_size=settings.whisper_beam_size,
            temperature=settings.whisper_temperature,
            condition_on_previous_text=False,
            no_speech_threshold=settings.whisper_no_speech_threshold,
            log_prob_threshold=settings.whisper_log_prob_threshold,
            compression_ratio_threshold=settings.whisper_compression_ratio_threshold,
            repetition_penalty=settings.whisper_repetition_penalty,
            no_repeat_ngram_size=settings.whisper_no_repeat_ngram_size,
            vad_filter=False,
        )
        result = []
        for part in parts:
            text = part.text.strip()
            # Prompt fragments can be echoed on weak audio.
            words = re.findall(r"\w+", text.casefold())
            echo = (
                settings.whisper_medical_prompt
                and len(words) >= 6
                and " ".join(words) in MEDICAL_PROMPT.casefold()
            )
            if echo or not reliable(part) or not meaningful(text):
                if not result or result[-1] != "[unclear]":
                    result.append("[unclear]")
                continue
            result.append(text)
        if result == ["[unclear]"]:
            return ""
        return " ".join(result)


class SpeechBuffer:
    """Per-speaker Silero context, noise estimate and pending utterance."""

    def __init__(self) -> None:
        self.context = deque(maxlen=4)
        self.padding = deque(maxlen=round(settings.vad_speech_pad_ms / FRAME_MS))
        self.frames: list[bytes] = []
        self.start = self.last_voice = self.end = 0
        self.voiced_ms = self.strong_ms = 0
        self.noise = 0.0

    def voice_end(self, pcm: bytes) -> int:
        if len(pcm) != SAMPLES * 2:
            raise ValueError("Invalid PCM frame")
        self.context.append(pcm)
        audio = samples(b"".join(self.context))
        rms = float(np.std(audio[-SAMPLES:]))
        if rms <= settings.vad_min_rms:
            self.noise *= 0.95
            return 0
        # Score only the new 200 ms. The first 32 ms window overlaps old audio by 24 ms.
        scores = get_vad_model()(np.pad(audio, (-len(audio) % 512, 0))).ravel()[-7:]
        if max(scores) < settings.vad_threshold / 2:
            self.noise = 0.95 * self.noise + 0.05 * rms
        floor = min(4 * settings.vad_min_rms, 1.3 * self.noise)
        end = 0
        for i, score in enumerate(scores):
            if score < settings.vad_threshold:
                continue
            strong = score >= settings.vad_short_threshold
            if rms < floor and not strong:
                continue
            duration = 32 if i else FRAME_MS - 6 * 32
            self.voiced_ms += duration
            if strong:
                self.strong_ms += duration
            end = FRAME_MS - (6 - i) * 32
        return end

    def push(self, ms: int, pcm: bytes) -> tuple[int, int, bytes] | None:
        voice = self.voice_end(pcm)
        self.end = ms + FRAME_MS
        if voice:
            if not self.frames:
                self.start = ms
                self.frames.extend(self.padding)
                self.padding.clear()
            self.last_voice = ms + voice
        elif not self.frames:
            self.padding.append(pcm)
            return None
        self.frames.append(pcm)
        if (
            self.end - self.last_voice >= settings.vad_min_silence_ms
            or len(self.frames) * FRAME_MS
            >= settings.max_segment_duration_seconds * 1000
        ):
            return self.flush()
        return None

    def flush(self) -> tuple[int, int, bytes] | None:
        if not self.frames:
            return None
        # A brief, high-confidence response can be shorter than the usual speech minimum.
        enough = (
            self.voiced_ms >= settings.vad_min_speech_ms
            or self.strong_ms >= settings.vad_short_speech_ms
        )
        result = (
            (self.start, self.last_voice, b"".join(self.frames)) if enough else None
        )
        self.frames.clear()
        self.voiced_ms = self.strong_ms = 0
        return result
