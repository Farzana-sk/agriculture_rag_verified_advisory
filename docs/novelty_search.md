# Fresh novelty search log (Review 2)

Date: 09-12-2026. Tool: general web search (results from arXiv, MDPI, ResearchGate, GitHub). Google Scholar and IEEE Xplore were NOT searched directly: [TEAM TO REPEAT and append].

## Queries
1. retrieval-augmented generation answer verification abstain unsupported answers agriculture farmers advisory hallucination
2. multilingual Telugu Hindi agricultural question answering RAG voice farmers LLM
3. cosine similarity answer-context threshold hallucination detection RAG refuse to answer selective prediction

## Papers examined
| Paper | What it does | Left open |
|---|---|---|
| Collini et al., CA-RAG, IEEE Access 13, 2025 (doi 10.1109/ACCESS.2025.3614553) | Answer-vs-chunk cosine/dot-product filter; "no context provided" below threshold (tau = 0.6); English benchmarks + custom set | Agriculture, Telugu/Hindi, voice; threshold trade-off |
| Jegede et al., Math. Comput. Appl. 31(5):174, 2026 (mdpi.com/2297-8747/31/5/174) | English-Spanish farm advisory; LLM judge checks each claim against passages, removes unsupported claims | Indian languages; cheap embedding gate; threshold curve |
| Reza et al., arXiv:2608.14886, Aug 2026 | Bengali agri retrieval benchmark; retrieval varies by query type/language; no runtime verification | Effect of retrieval variance on a release gate |
| Fanuel et al., AgriRegion, arXiv:2512.10114, Dec 2025 (seen, not used on slide) | Region-aware retrieval; faithfulness measured offline (RAGAS), no runtime gate or abstention | Runtime verification, multilingual |

## Verdict
No paper found that measures an embedding-similarity release gate for Telugu/Hindi/English agricultural voice advice with a tau trade-off analysis. Not proof of absence.
