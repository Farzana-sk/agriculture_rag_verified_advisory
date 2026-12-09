# M3 - Speech-to-text evaluation

Model: Groq Whisper (`whisper-large-v3-turbo`). Language hint: off (auto-detect).
Recordings evaluated: 25 of 25 listed; failed: 0; no audio file: 0.

| Language | n | WER | CER | chrF | Mean latency (s) |
|---|---|---|---|---|---|
| en | 10 | 0.192 | 0.090 | 83.7 | 0.79 |
| hi | 5 | 1.000 | 1.053 | 0.0 | 4.00 |
| te | 10 | 1.117 | 1.214 | 0.9 | 0.74 |
| all | 25 | 0.723 | 0.732 | 33.8 | 1.41 |

WER/CER are fractions (lower is better); chrF is 0-100 (higher is better).
Text is NFC-normalised, case-folded, punctuation removed before scoring.

## Five worst recordings

| id | WER | reference | hypothesis |
|---|---|---|---|
| T09 | 1.67 | టమాటా విత్తనాలను ఏ మందుతో శుద్ధి చేయాలి? | Tam at armid pan alanwyd man dŵd o siwdz ddicheiali |
| T08 | 1.50 | మిరప విత్తన మోతాదు ఎంత? | Mirapa mit ta ha mota duenta. |
| T05 | 1.14 | తిరుపతి 1 వేరుశనగ రకం పంట కాలం ఎంత? | Dirupa diocati me rusha nagarra can pantacala nenta. |
| H05 | 1.00 | गन्ने की कटाई कब करनी चाहिए? | じゃねきこたいかぶかにちゃへ |
| H04 | 1.00 | टमाटर के बीजों का उपचार कैसे करें? | Tomato, che video caccia, che seccare? |
