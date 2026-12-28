# Synthetic 19-turn final draft comparison

The same synthetic conversation was used in both runs. Groq served openai/gpt-oss-120b. Each evaluation ran final drafting and checked persisted JSON inside a transaction that was rolled back. Elapsed times include the test harness and database operations. Speech recognition was bypassed. The model varied between development runs, so these are individual observations.

## Previous run · 3.22 seconds

The previous model response had four nonempty values. Only Diagnosis and Follow Up passed validation. The previous test captured the text but did not retain a complete raw JSON response.

| Field | Previous model text |
|---|---|
| Complaint | Fever, headache (rated 6/10), dry cough, weak and tired, body pain, and reduced appetite for the past four days; denies breathing problems or chest pain. |
| Diagnosis | Suspicion of viral upper respiratory tract infection. |
| Follow Up | Return within 3 days. |
| Comments | Patient reports a history of diabetes for five years. Family history includes father with blood sugar issues and mother with hypertension. Vitals: blood pressure 120 over 80, oxygen saturation 98%, pulse rate 86 beats per minute. |

## Updated run · 4.57 seconds

These are the raw model values before validation. Timestamps stand in for the generated segment UUIDs. The provider set needs_review only on the diabetes history.

| Field | Citation | Raw model value | Validation |
|---|---|---|---|
| Complaint | 0:53 | Fever, headache, and dry cough for the past four days. | Retained with shared timing |
| Complaint | 0:53 | Weakness and fatigue. | Retained without duration |
| Complaint | 1:42 | Headache rated 6 out of 10. | Excluded. The answer does not clearly state a score |
| Complaint | 1:51 | No breathing problem. | Excluded. Question only and unclear combined denial |
| Complaint | 1:51 | No chest pain. | Excluded for the same reason |
| Complaint | 1:51 | Body pain. | Retained using the explicit reply at 2:00 |
| Complaint | 1:51 | Reduced appetite. | Retained using the explicit reply at 2:00 |
| Diagnosis | 4:42 | Suspicion of viral upper respiratory tract infection. | Retained as suspected |
| Follow Up | 5:09 | Return within 3 days. | Retained |
| Comments | 1:23 | Temperature was 101°F yesterday. | Retained with timing |
| Comments | 2:35 | Patient reports diabetes for the last five years. | Retained with a warning, no subtype |
| Comments | 3:05 | Blood pressure 120 over 80. | Retained as 120/80 |
| Comments | 3:05 | Oxygen saturation 98%. | Retained |
| Comments | 3:05 | Pulse rate 86 beats per minute. | Retained |
| Comments | 4:17 | Father has diabetes. | Excluded. “Blood sugar” does not establish diabetes |
| Comments | 4:17 | Mother has hypertension. | Retained with family history warning |

## Validated output

| Field | Saved value |
|---|---|
| Complaint | Fever, headache and dry cough for the past four days. Weakness and fatigue. Body pain. Reduced appetite. |
| Diagnosis | Suspicion of viral upper respiratory tract infection. |
| Prescription | Empty |
| Follow Up | Return within 3 days. |
| Other Rx | Empty |
| Comments | Temperature was 101°F yesterday. Patient reports diabetes for the last five years. Blood pressure 120/80. Oxygen saturation 98%. Pulse rate 86 beats per minute. Mother has hypertension. |
| Outcome | Empty |

Complaint requires checking the rating, scale and which symptoms were denied. Comments requires checking the condition wording and conflicting family history. Both also flag excluded details. The father's exact condition, headache severity and scope of denial remain unresolved. No definitive subtype was stated. All four expected measurements were retained. The temperature recovery path was exercised separately with mocked omissions.

### Development replay checks

Check the outgoing ordered IDs (seg0, seg1, …) and the persisted UUID references separately. A citation must resolve to the supplied consultation. Check symptom wording against the cited turn even when a UUID resolves. Look for dropped negatives, side corrections, unclear medicine names and changes in certainty. The validation span records field-specific rejection reasons. A field may contain accepted statements while another clause was rejected. Development capture sends content to Langfuse Cloud when enabled. Use synthetic conversations only.
