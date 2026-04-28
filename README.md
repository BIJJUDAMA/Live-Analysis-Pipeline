# Analysis Pipeline

A real-time, multi-agent analysis system for audio transcripts leveraging the Gemini Multimodal Live API. This project implements a sophisticated backend pipeline that processes live audio to extract facts, conduct research, and provide scored verdicts through a structured multi-agent workflow.

## Overview

The system captures live audio, streams it to Gemini for transcription, and then fans out the resulting transcript blocks to a series of specialized workers. These workers build a longitudinal knowledge state, perform semantic analysis, and reach a consensus on the information presented.

## Key Features

- **Real-Time Audio Ingestion**: Streams PCM audio via WebSockets to the Gemini Live API.
- **Multi-Agent Fan-Out**: Specialized workers for Semantic Analysis, Research, Skepticism, and Knowledge State management.
- **Dynamic Meta-Orchestration**: Automatically generates expert personas and skills for each transcript block based on session history.
- **Structured Longitudinal Memory**: Maintains a consistent state of facts, diagnoses, and inconsistencies across the entire session.
- **LangGraph Consensus Pipeline**: A sophisticated scoring and refinement loop (Explorer -> Critic -> Refiner -> Judge) to ensure high-quality output.
- **Interactive Dashboard**: Real-time visualization of the pipeline, metrics, and session reports.

## Architecture

### Backend Pipeline
The backend is built on a non-blocking, event-driven architecture using Redis as a message broker:
1. **GeminiLiveSession**: Manages the connection to Gemini and produces transcript blocks.
2. **Workers**: Independent processes that consume block events and publish specialized analysis.
3. **Verdict Assembly**: Uses LangGraph to synthesize worker outputs into a final scored verdict.

### Meta-Orchestrator
Dynamically rewrites agent instructions at runtime. It uses four continuity channels:
- Immediate transcript text
- Continuity window (last 2 blocks)
- Long-horizon reflection (summarized every 3 blocks)
- Structured knowledge state

### Knowledge State Framework
Preserves structured facts (allergies, medications, measurements) to prevent information loss and detect contradictions across long sessions.

### Scoring Framework
Supports `realworld` and `strict` modes with adaptive convergence thresholds based on transcript quality and risk cues.

## Getting Started

### Prerequisites
- Docker and Docker Compose
- Gemini API Key

### Installation

1. Clone the repository.
2. Create a `.env` file from the example:
   ```bash
   cp .env.example .env
   ```
3. Add your `GEMINI_API_KEY` to the `.env` file.

### Running with Docker

Start the entire stack (Redis and the App):
```bash
docker-compose up --build
```

The application will be available at:
- Frontend: `http://localhost:8000` (or as configured in your frontend setup)
- Backend API: `http://localhost:8000`

### Local Development

If you prefer to run components manually:

1. **Start Redis**:
   ```bash
   docker run -p 6379:6379 redis:alpine
   ```

2. **Run Backend**:
   ```bash
   cd app
   pip install -r requirements.txt
   python main.py
   ```

3. **Run Frontend**:
   ```bash
   cd app/frontend
   npm install
   npm run dev
   ```

## Documentation

For detailed technical specifications, refer to the `docs/` directory:
- [Backend Pipeline](docs/BACKEND_PIPELINE.md)
- [Meta-Orchestrator](docs/META_ORCHESTRATOR.md)
- [Knowledge State Framework](docs/KNOWLEDGE_STATE_FRAMEWORK.md)
- [Scoring Framework](docs/SCORING_FRAMEWORK.md)
