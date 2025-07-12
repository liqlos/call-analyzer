# Call Analyzer

<div align="center">
  <p>
    <a href="#-features">Features</a> •
    <a href="#-quick-start">Quick Start</a> •
    <a href="#-api-reference">API Reference</a> •
    <a href="#-development">Development</a> •
    <a href="#-deployment">Deployment</a> •
    <a href="#-troubleshooting">Troubleshooting</a>
  </p>
</div>

A high-performance web application for analyzing and searching through call transcripts with synchronized audio playback, featuring automatic speech recognition and speaker diarization.

## ✨ Features

### 🎙️ Audio Processing
- **Batch Upload**: Upload multiple audio files at once for processing
- **Automatic Speech-to-Text**: Russian language transcription using OpenAI's Whisper
- **Advanced Emotion Analysis**: Real-time emotion detection in audio segments using wav2vec2-based deep learning model
- **Multiple Formats**: Support for MP3, WAV, OGG, and other common audio formats
- **Configurable Models**: Choose from different model sizes (tiny, base, small, medium, large)

### 🗣️ Speaker Management
- **Speaker Diarization**: Identify and separate different speakers
- **Global Speaker Identification**: Track speakers across multiple calls
- **Speaker Metadata**: Store and manage speaker information (names, roles, etc.)

#### 🔈 Speaker Diarization & Global Clustering
The system separates who-said-what with a two-stage approach:

1. **Per-file diarization & embedding extraction**
   - Whisper segments each call into utterances.
   - For every segment we extract a 768-D speaker embedding with `pyannote/embedding` (or SpeechBrain fallback).
   - Embeddings are **saved** inside each transcription JSON (`speaker_embedding`), so we never need to re-embed.

2. **Global speaker management** (`backend/speaker_manager.py`)
   - Keeps a FAISS `IndexFlatIP` of **average** embeddings per speaker (cosine similarity on L2-normalised vectors).
   - APIs let you list, rename, delete or add embeddings to speakers.

3. **Re-compute Global Speakers** (`POST /api/audio/speakers/recompute`)
   - Loads **all** stored embeddings, initially treating **every segment as a new speaker**.
   - **Hierarchical merging loop**:
     ```text
     while speakers_per_call > MAX_SPEAKERS + 1 and   # defaults: MIN=2, MAX=2
           most_similar_pair.sim >= SPEAKER_MERGE_MIN_SIM:  # default 0.05
         merge(most_similar_pair)
     ```
   - Each merge joins the two closest speakers, updates the FAISS index and logs e.g.:
     ```
     [Merge] spk_a <- spk_b (sim=0.22) → 14 speakers
     ```
   - Stops as soon as the speaker-to-call ratio is within range (1-3 by default) **or** no pair is similar enough, preventing over-merging.

4. **Environment knobs**
   | Variable | Default | Description |
   |----------|---------|-------------|
   | `MIN_SPEAKERS` / `MAX_SPEAKERS` | `2` / `2` | Target speakers per call (±1 delta allowed) |
   | `SPEAKER_MERGE_MIN_SIM` | `0.05` | Lowest cosine similarity allowed when merging |
   | `SPEAKER_SIM_STEP` | `0` | Per-file adaptive threshold step (set to `0` when using hierarchical merging) |
   | `SPEAKER_SIM_FLOOR` / `SPEAKER_SIM_CEILING` | `0.05` / `0.25` | Bounds if you re-enable threshold-based mode |

This design lets you upload new calls once, then iteratively refine speaker clusters **without re-embedding or re-transcribing audio**—the heavy work is done only once.


### 🔍 Search & Analytics
- **Semantic Search**: Natural language search through transcriptions
- **Context-Aware**: Understands meaning and context in Russian
- **Relevance Ranking**: Results sorted by relevance with timestamps
- **Emotion Insights**: View emotional tone for each search result and overall call sentiment

### 🎧 Playback & Synchronization
- **Synchronized Playback**: Listen to audio while following along with the transcript
- **Precise Seeking**: Jump to specific points in the conversation
- **Performance Optimized**: Caching for smooth playback

## 🚀 Quick Start

### Prerequisites

- Docker 20.10+ and Docker Compose 2.0+
- Python 3.10+ (for local development)
- NVIDIA Container Toolkit (for GPU acceleration, optional)
- HuggingFace authentication token (for pyannote models)
- At least 8GB RAM (16GB recommended)
- At least 10GB free disk space for models and data

### Setup Instructions

1. **Clone the repository** and navigate to the project directory:
   ```bash
   git clone https://github.com/yourusername/call-analyzer.git
   cd call-analyzer
   ```

2. **Configure the environment**:
   - Edit the `.env` file with your HuggingFace token and other settings
   - Set `DEVICE=cuda` if you have an NVIDIA GPU, or `DEVICE=cpu` for CPU-only
   - Adjust other settings as needed

3. **Start the services**:
   ```bash
   docker-compose up -d
   ```
   
   The first run will download the required models, which may take some time depending on your internet connection.

5. **Access the application**:
   - Frontend: http://localhost:3000
   - API Documentation: http://localhost:8000/docs
   - Health Check: http://localhost:8000/health

## 📚 API Reference

### Authentication

All API endpoints (except `/health`) require authentication using an API key. Include the API key in the `X-API-Key` header with each request.

```http
GET /api/status
X-API-Key: your-api-key-here
```

### Rate Limiting

- 100 requests per minute per IP address
- 1000 requests per hour per API key

### Base URLs

- Development: `http://localhost:8000`
- Production: `https://api.call-analyzer.example.com/v1`

### Endpoints

#### Audio Processing

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/audio/upload/batch` | Upload multiple audio files for processing |
| `GET`  | `/api/audio/tasks/{task_id}` | Get status of a processing task |
| `GET`  | `/api/audio/tasks` | List all processing tasks |
| `DELETE` | `/api/audio/tasks/clear` | Remove old completed tasks |

**Note**: Audio processing includes emotion analysis by default. Emotion data is stored with each segment.

#### Speaker Management

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/api/speakers` | List all speakers |
| `POST` | `/api/speakers` | Create a new speaker |
| `GET`  | `/api/speakers/{speaker_id}` | Get speaker details |
| `PUT`  | `/api/speakers/{speaker_id}` | Update speaker information |
| `DELETE` | `/api/speakers/{speaker_id}` | Delete a speaker |
| `POST` | `/api/speakers/recompute` | Recompute global speaker clusters |

#### Search

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/api/search` | Search through transcriptions with emotion data |
| `POST` | `/api/rebuild-index` | Rebuild the search index |
| `POST` | `/api/clean-data` | Delete all uploads, transcriptions and indices |

#### Settings

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/api/config` | Retrieve current application settings |
| `PUT` | `/api/config` | Update application settings (model, token, language) |
| `POST` | `/api/config/reset` | Reset settings to defaults |

> Note: Whisper model can be changed only when no data exists (upload & index cleared).

#### System

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/health` | Health check |
| `HEAD` | `/health` | Lightweight health check |
| `GET`  | `/api/status` | Detailed system status |

### Example Requests

#### Batch Upload

Upload multiple audio files for batch processing:

```http
POST /api/audio/upload/batch
Content-Type: multipart/form-data
X-API-Key: your-api-key-here

{
  "files": [audio_file1.mp3, audio_file2.wav, ...], // Up to 5000 files supported
  "language": "ru"
}
```

**Response (201 Created):**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "total_files": 3,
  "created_at": "2025-06-25T13:45:00.000Z"
}
```

#### Get Task Status

```http
GET /api/audio/tasks/550e8400-e29b-41d4-a716-446655440000?include_files=true
X-API-Key: your-api-key-here
```

**Response (200 OK):**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "transcribation",
  "progress": {
    "current": 1,
    "total": 3,
    "completed": 0
  },
  "created_at": 1687707900.0,
  "updated_at": 1687707910.0,
  "language": "ru",
  "files": [
    {
      "filename": "call1.mp3",
      "status": "transcribation",
      "details": "Transcribing..."
    },
    {
      "filename": "call2.mp3",
      "status": "pending"
    },
    {
      "filename": "call3.mp3",
      "status": "pending"
    }
  ]
}
```

## 🛠 Development

### Local Setup

1. **Create and activate virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: .\venv\Scripts\activate
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   pip install -r requirements-dev.txt
   ```

3. **Set up environment variables**
   ```bash
   cp .env.example .env
   # Edit .env with your configuration
   ```

4. **Run the development server**
   ```bash
   uvicorn backend.main:app --reload
   ```

## 🐳 Deployment

### Docker Compose

The recommended way to deploy the application is using Docker Compose:

```yaml
version: '3.8'

services:
  api:
    build: .
    ports:
      - "8000:8000"
    environment:
      - DEVICE=${DEVICE:-cpu}
      - HUGGINGFACE_TOKEN=${HUGGINGFACE_TOKEN}
    volumes:
      - ./data:/app/data
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]

class SearchResult(BaseModel):
    text: str
    start_time: float
    file_name: str
    audio_file: str
    speaker: str
    speakers: List[str]
    score: float
    emotions: Dict[str, float] = Field(default_factory=dict)  # Emotion probabilities
    dominant_emotion: Optional[str] = None  # Dominant emotion for the segment
```

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `DEVICE` | Processing device (`cuda` or `cpu`) | `cpu` |
| `HUGGINGFACE_TOKEN` | HuggingFace API token for model access | - |
| `API_KEYS` | Comma-separated list of valid API keys | - |
| `LOG_LEVEL` | Logging level | `INFO` |
| `MODEL_SIZE` | Whisper model size | `base` |

## 🚨 Troubleshooting

### Common Issues

**Slow Transcription**
- Ensure you're using a GPU if available
- Try a smaller model size (e.g., `base` or `small` instead of `large`)
- Check system resources (CPU/GPU usage, memory)

**Authentication Errors**
- Verify your API key is correct and included in requests
- Check that the `X-API-Key` header is properly set

**Model Loading Issues**
- Ensure you have a valid HuggingFace token
- Check disk space (models can be several GB)
- Verify internet connectivity for model downloads
- For some HuggingFace models (e.g. **pyannote/embedding** or specific Whisper checkpoints) you must **click “Agree” to the model license/terms** on the model page before your token is allowed to download it. If a download 401’s even with a valid token, visit the model page in your browser and accept the usage conditions, then retry.

### Performance Tips
- Use `DEVICE=cuda` for GPU acceleration
- The first transcription will be slower as models are loaded
- Processing time scales with audio length and model size
- For production, consider using a larger instance with more CPU/RAM

## API Endpoints

### Batch Upload

Upload multiple audio files for batch processing:

```
POST /api/audio/upload/batch
```

**Request Headers:**
- `Content-Type`: multipart/form-data

**Form Data:**
- `files`: List of audio files to process (required)
- `language`: Language code (default: "ru")

**Response (201 Created):**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "total_files": 3,
  "created_at": "2025-06-25T13:45:00.000Z"
}
```

### Get Task Status

Get the status of a batch processing task:

```
GET /api/audio/tasks/{task_id}
```

**Query Parameters:**
- `include_files`: Include detailed file information (default: true)

**Response (200 OK):**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "transcribation",
  "progress": {
    "current": 1,
    "total": 3,
    "completed": 0
  },
  "created_at": 1687707900.0,
  "updated_at": 1687707910.0,
  "language": "ru",
  "files": [
    {
      "filename": "call1.mp3",
      "status": "transcribation",
      "details": "Transcribing..."
    },
    {
      "filename": "call2.mp3",
      "status": "pending"
    },
    {
      "filename": "call3.mp3",
      "status": "pending"
    }
  ]
}
```

### List All Tasks

List all batch processing tasks with pagination:

```
GET /api/audio/tasks
```

**Query Parameters:**
- `limit`: Number of tasks to return (default: 100, max: 1000)
- `offset`: Number of tasks to skip (default: 0)
- `include_files`: Include detailed file information (default: false)

**Response (200 OK):**
```json
{
  "tasks": [
    {
      "task_id": "550e8400-e29b-41d4-a716-446655440000",
      "status": "completed",
      "progress": {
        "current": 3,
        "total": 3,
        "completed": 3
      },
      "created_at": 1687707900.0,
      "updated_at": 1687707930.0,
      "language": "ru"
    }
  ],
  "total": 1,
  "limit": 100,
  "offset": 0
}
```

### Clear Old Tasks

Remove completed tasks older than a specified number of days:

```
DELETE /api/audio/tasks/clear
```

**Query Parameters:**
- `days_old`: Remove tasks older than this many days (default: 7)

**Response (200 OK):**
```json
{
  "message": "Cleared 5 old tasks",
  "status": "success"
}
```

**Response (when no tasks to clear):**
```json
{
  "message": "No tasks older than 7 days to clear",
  "status": "success"
}
```

## Prerequisites

- Docker and Docker Compose
- Node.js (for local development)
- Python 3.10+ (for local backend development)

## Project Structure

```
call-analyzer-ui/
├── backend/               # Backend service
│   ├── app/               # Application code
│   └── data/              # Persistent data
├── frontend/              # Frontend service
│   ├── public/            # Static files
│   └── src/               # Source code
├── docker-compose.yml      # Docker Compose configuration
└── .env.example           # Example environment variables
```

## 🙏 Acknowledgments

- [OpenAI Whisper](https://github.com/openai/whisper) for speech recognition
- [pyannote.audio](https://github.com/pyannote/pyannote-audio) for speaker diarization
- [FastAPI](https://fastapi.tiangolo.com/) for the web framework
- [FAISS](https://github.com/facebookresearch/faiss) for efficient similarity search

## License

[MIT](LICENSE)
