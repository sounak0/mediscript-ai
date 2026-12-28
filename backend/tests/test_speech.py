import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("faster_whisper")

import numpy as np

from app.core.settings import Settings, settings
from app.workers.speech import Recognizer, SpeechBuffer, meaningful, reliable, samples


def test_silence_padding_boundary_and_tail(monkeypatch):
    buf = SpeechBuffer()
    silence = bytes(6400)
    for ms in range(0, 1000, 200):
        assert buf.push(ms, silence) is None
    assert buf.flush() is None
    monkeypatch.setattr(
        "app.workers.speech.get_vad_model", lambda: lambda audio: np.ones(7)
    )
    voiced = b"\x00\x01\x00\xff" * 1600
    assert buf.push(1000, voiced) is None
    for ms in range(1200, 2200, 200):
        assert buf.push(ms, silence) is None
    assert buf.push(2200, silence) == (1000, 1200, silence * 2 + voiced + silence * 6)
    # A one-second pause should keep both words together.
    assert buf.push(2400, voiced) is None
    for ms in range(2600, 3600, 200):
        assert buf.push(ms, silence) is None
    assert buf.push(3600, voiced) is None
    assert buf.flush() == (2400, 3800, voiced + silence * 5 + voiced)
    assert buf.flush() is None


def test_max_segment_keeps_frames_in_order(monkeypatch):
    monkeypatch.setattr(
        "app.workers.speech.get_vad_model", lambda: lambda audio: np.ones(7)
    )
    buf = SpeechBuffer()
    frames = [bytes([n, 1, n, 255]) * 1600 for n in range(126)]
    for i, frame in enumerate(frames[:124]):
        assert buf.push(i * 200, frame) is None
    assert buf.push(24800, frames[124]) == (0, 25000, b"".join(frames[:125]))
    assert buf.push(25000, frames[125]) is None
    assert buf.flush() == (25000, 25200, frames[125])
    assert buf.flush() is None


def test_worker_configuration(monkeypatch):
    model = Mock()
    monkeypatch.setattr("app.workers.speech.WhisperModel", model)
    recognizer = Recognizer()
    model.assert_called_once_with(
        "medium.en", device="cpu", compute_type="int8", cpu_threads=6, num_workers=1
    )
    model.return_value.transcribe.return_value = ([], None)
    for _ in range(2):
        recognizer._decode(b"\x00\x01\x00\xff" * 1600)
    model.assert_called_once()
    params = model.return_value.transcribe.call_args.kwargs
    assert params["beam_size"] == 5 and params["temperature"] == 0.0
    assert settings.vad_threshold == 0.50 and settings.vad_min_speech_ms == 250


def test_legacy_settings_and_pcm(monkeypatch):
    monkeypatch.setenv("WHISPER_LANGUAGE", "auto")
    monkeypatch.setenv("WHISPER_MODEL_SIZE", "small")
    config = Settings()
    assert config.whisper_model_size == "small.en" and config.whisper_language == "en"
    audio = samples(bytes.fromhex("0080 0000 0040 ff7f"))
    assert audio.dtype == np.float32
    np.testing.assert_array_equal(audio, [-1, 0, 0.5, 32767 / 32768])


@pytest.mark.parametrize(
    "text",
    [
        "",
        "...",
        "ව" * 20,
        "흐" * 15,
        "अच्छा लग रहा है",
        "zzzzzzzzz",
        "the " * 8,
        "to do " * 5,
        "I am fine. " * 4,
    ],
)
def test_invalid_transcript(text):
    assert not meaningful(text)


@pytest.mark.parametrize(
    "text",
    [
        "Yes",
        "No.",
        "Okay",
        "Three days",
        "No allergies",
        "I had had pain",
        "Very, very mild.",
        "Metformin 500 mg, SpO₂ 98%, 0.5 mL",
        "100000",
        "120/80",
    ],
)
def test_meaningful_transcript(text):
    assert meaningful(text)


def test_fragmented_weak_decode():
    part = SimpleNamespace(
        text="a long string of fragmented words",
        tokens=list(range(19)),
        start=0,
        end=3,
        avg_logprob=-0.9,
        no_speech_prob=0.15,
        compression_ratio=0.8,
    )
    assert not reliable(part)
    part.avg_logprob = -0.4
    assert reliable(part)
    part.avg_logprob = -0.9
    part.text = "Metformin 500 milligrams twice daily."
    assert reliable(part)


def test_decoder_quality_signals():
    part = SimpleNamespace(
        text="No.",
        tokens=[1, 2],
        start=0,
        end=0.3,
        avg_logprob=-1.1,
        no_speech_prob=0.05,
        compression_ratio=0.5,
    )
    assert reliable(part)
    part.no_speech_prob = 0.9
    assert not reliable(part)
    part.no_speech_prob = 0.05
    part.compression_ratio = 3
    assert not reliable(part)
    part.compression_ratio = 0.5
    part.tokens = list(range(20))
    assert not reliable(part)
    recognizer = Recognizer.__new__(Recognizer)
    recognizer.model = Mock()
    recognizer.model.transcribe.return_value = ([part], None)
    assert not recognizer._decode(b"\x00\x01\x00\xff" * 1600)
    params = recognizer.model.transcribe.call_args.kwargs
    assert params["language"] == "en" and params["task"] == "transcribe"
    assert not params["vad_filter"] and not params["condition_on_previous_text"]


def segments(pcm):
    buf = SpeechBuffer()
    padded = bytes(12800) + pcm + bytes(44800)
    output = []
    for i in range(0, len(padded), 6400):
        item = buf.push(i // 32, padded[i : i + 6400].ljust(6400, b"\0"))
        if item:
            output.append(item)
    assert buf.flush() is None
    return output


def test_non_speech_never_reaches_decoder():
    t = np.arange(48000) / 16000
    noise = np.random.default_rng(555).normal(0, 1, len(t))
    fan = np.sin(t * 2 * np.pi * 100) * 900 + np.convolve(
        noise, np.ones(8) * 150, "same"
    )
    typing = noise * np.exp(-180 * (t % 0.12)) * 6000
    burst = noise * (t < 0.08) * 6000
    for audio in (t * 0, fan, typing, burst):
        assert segments(audio.astype("<i2").tobytes()) == []


def test_weak_and_short_vad(monkeypatch):
    scores = np.full(7, 0.75)
    monkeypatch.setattr(
        "app.workers.speech.get_vad_model", lambda: lambda audio: scores
    )
    voice = b"\x00\x01\x00\xff" * 1600
    assert not segments(voice)
    assert len(segments(voice * 2)) == 1
    scores[:] = 0.99
    assert len(segments(voice)) == 1
    scores[:4] = 0
    assert not segments(voice)


@pytest.mark.skipif(
    os.getenv("RUN_SPEECH_TEST") != "1", reason="Requires cached model and espeak-ng"
)
def test_english_speech(synthesize):
    recognizer = Recognizer()
    cases = [
        ("en-us", "Yes", 1, "yes"),
        ("en-us", "No", 1, "no"),
        ("en-us", "Okay", 1, "ok"),
        ("en-us", "Three days", 1, "days"),
        ("en-us", "No allergies", 1, "allerg"),
        ("en-us", "I have a headache today.", 0.04, "headache"),
        ("en-us", "Metformin five hundred milligrams twice daily.", 1, "500"),
        # Phonetic English with eSpeak's Hindi voice is an accent proxy only.
        ("hi", "आई हैव अ फीवर फ़ॉर थ्री डेज़", 1, "days"),
        ("hi", "मुझे आज बहुत अच्छा लग रहा है।", 1, None),
    ]
    for lang, phrase, gain, keyword in cases:
        chunks = segments(synthesize(lang, phrase, gain))
        assert len(chunks) == 1
        result = recognizer._decode(chunks[0][2]).casefold()
        if keyword:
            assert keyword in result
        else:
            assert not result


def test_adaptive_floor_preserves_quiet_confident_speech(monkeypatch):
    scores = np.full(7, 0.05)
    monkeypatch.setattr(
        "app.workers.speech.get_vad_model", lambda: lambda audio: scores
    )
    buf = SpeechBuffer()
    fan = b"\x00\x02\x00\xfe" * 1600
    quiet = b"\x20\x00\xe0\xff" * 1600
    for ms in range(0, 2000, 200):
        assert buf.push(ms, fan) is None
    scores[:] = 0.75
    assert buf.push(2000, quiet) is None
    assert not buf.frames
    scores[:] = 0.99
    buf.push(2200, quiet)
    assert buf.flush() is not None
    with pytest.raises(ValueError, match="Invalid PCM frame"):
        buf.push(2400, b"bad")


def test_medical_prompt_is_configurable(monkeypatch):
    from app.workers.speech import MEDICAL_PROMPT

    recognizer = Recognizer.__new__(Recognizer)
    recognizer.model = Mock()
    recognizer.model.transcribe.return_value = ([], None)
    for enabled in (False, True):
        monkeypatch.setattr(settings, "whisper_medical_prompt", enabled)
        recognizer._decode(b"\x00\x01\x00\xff" * 1600)
        params = recognizer.model.transcribe.call_args.kwargs
        assert params["initial_prompt"] == (MEDICAL_PROMPT if enabled else None)
        assert params["condition_on_previous_text"] is False


def test_partial_decode_keeps_clear_speech_and_marks_gap():
    recognizer = Recognizer.__new__(Recognizer)
    recognizer.model = Mock()

    def part(text, confidence):
        return SimpleNamespace(
            text=text,
            start=0,
            end=2,
            tokens=[1, 2],
            avg_logprob=confidence,
            no_speech_prob=0.8,
            compression_ratio=1,
        )

    recognizer.model.transcribe.return_value = (
        [
            part(" I have a fever.", -0.1),
            part(" nonsense", -1.5),
            part(" more nonsense", -1.5),
            part(" No allergies.", -0.2),
        ],
        None,
    )
    assert (
        recognizer._decode(b"\x00\x01\x00\xff" * 1600)
        == "I have a fever. [unclear] No allergies."
    )


def test_decoder_skips_silence_and_prompt_echo(monkeypatch):
    monkeypatch.setattr(settings, "whisper_medical_prompt", True)
    recognizer = Recognizer.__new__(Recognizer)
    recognizer.model = Mock()
    assert recognizer._decode(bytes(32000)) == ""
    recognizer.model.transcribe.assert_not_called()
    recognizer.model.transcribe.return_value = (
        [SimpleNamespace(text="An English conversation between a doctor and")],
        None,
    )
    assert recognizer._decode(b"\x00\x01\x00\xff" * 1600) == ""
