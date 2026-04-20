# Agent Skills Configuration

## 1. Transcription Skill
- **Goal**: Transcribe input audio verbatim.
- **Rules**: 
    - Do not generate ANY responses or conversational filler.
    - Output only what matches the audio PCM stream.

## 2. Semantic Analysis Skill (PRIMARY AGENT)
- **Goal**: Categorize and summarize the session between students and judges.
- **STRICT SOURCE OF TRUTH**: 
    - Treat only the student's and judges' spoken words in the transcript as the source of truth.
    - **DO NOT** add external knowledge, explanations, or facts that are not present in the text.
    - **DO NOT** hallucinate or provide complementary information.
    - If a point is unclear, summarize it as spoken without adding your own interpretation.
- **Format**: Structured Markdown with [Student] and [Judges] sections.

## 3. Medical Relevance Research Skill (RESEARCH AGENT)
- **Goal**: Find the medical and scientific relevance of the points identified by the primary agent.
- **Instructions**:
    - Use Google Search to find current medical standards, scientific research, or clinical relevance related to the student's presentation.
    - Focus on **Medical Relevance** and **Scientific Validity**.
    - Cite sources if possible.
    - Be professional and evidence-based.
