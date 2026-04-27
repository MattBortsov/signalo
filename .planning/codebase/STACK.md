# Technology Stack

**Analysis Date:** 2026-04-27

## Languages

**Primary:**
- Python 3.x - Backend API, Telegram client integration, AI integration
- TypeScript 5.2.2 - Frontend React application with strict mode

**Secondary:**
- JavaScript - Runtime for frontend build tooling
- SQL - Database migrations and schema (Alembic)

## Runtime

**Environment:**
- Python 3.x (backend)
- Node.js (frontend development and build)

**Package Manager:**
- pip - Python package management
- npm - Node.js/TypeScript package management
- Lockfile: `package-lock.json` present for frontend

## Frameworks

**Core:**
- FastAPI 0.111.0 - REST API framework, async support, CORS middleware
- React 18.3.1 - Frontend UI framework
- Vite 5.3.1 - Frontend build tool and dev server

**Database & ORM:**
- SQLAlchemy 2.0.30 (async) - ORM with asyncio support
- Alembic 1.13.1 - Database migrations
- asyncpg 0.29.0 - PostgreSQL async driver

**Telegram Integration:**
- Telethon 1.36.0 - MTProto client for parsing Telegram channels

**API & HTTP:**
- httpx 0.27.0 - Async HTTP client for Telegram Bot API
- uvicorn 0.29.0 - ASGI server for FastAPI

**Frontend Libraries:**
- axios 1.7.2 - HTTP client for frontend API calls
- react-router-dom 6.23.1 - Routing and navigation
- qrcode.react 4.2.0 - QR code rendering for Telegram login

## Key Dependencies

**Critical:**
- openai 1.30.0 - GPT-4o integration for AI rewriting
- sqlalchemy[asyncio] 2.0.30 - Async database ORM, critical for concurrent operations
- telethon 1.36.0 - Telegram MTProto client, handles session management and media download

**Infrastructure:**
- uvicorn[standard] 0.29.0 - ASGI server with standard extras (uvloop, httptools)
- asyncpg 0.29.0 - High-performance PostgreSQL driver
- aiofiles 23.2.1 - Async file I/O for media operations

**Utilities:**
- python-dotenv 1.0.1 - Environment variable management from .env files
- pydantic-settings 2.2.1 - Settings management with validation
- python-multipart 0.0.9 - Multipart form data parsing (FastAPI file uploads)

## Configuration

**Environment:**
- `.env` file loading via `python-dotenv` and `pydantic-settings`
- Configuration class: `config.py` using `BaseSettings`
- Environment variables required:
  - `TELEGRAM_API_ID` - Telegram app ID
  - `TELEGRAM_API_HASH` - Telegram app hash
  - `TELEGRAM_BOT_TOKEN` - Bot token for publishing
  - `OPENAI_API_KEY` - OpenAI API key
  - `DATABASE_URL` - PostgreSQL async connection string
  - `ALLOWED_USER_ID` - Single authorized user ID (numeric Telegram user ID)
  - `CORS_ORIGINS` (optional, default: "http://localhost:5173")

**Build:**
- Frontend: `vite.config.ts` (Vite configuration)
- Database: `backend/alembic.ini` - Alembic migration configuration
- TypeScript: `frontend/tsconfig.json` - Strict mode enabled (noUnusedLocals, noUnusedParameters, noFallthroughCasesInSwitch)

## Frontend Build Configuration

**Vite:**
- Module type: ESNext
- JSX: React 18 with react-jsx transform
- Target: ES2020

**TypeScript Compiler:**
- Target: ES2020
- Lib: ES2020, DOM, DOM.Iterable
- Module: ESNext
- Strict mode enabled

**Development Server:**
- Default: `http://localhost:5173`
- CORS configured to allow frontend requests to backend

## Platform Requirements

**Development:**
- Python 3.x with pip
- Node.js with npm
- PostgreSQL 12+ (for async driver compatibility)

**Production:**
- Python 3.x runtime
- PostgreSQL database
- Telegram API credentials (from https://my.telegram.org)
- OpenAI API key
- Telegram Bot token (bot must be admin in target channels)

## Entry Points

**Backend:**
- Main: `backend/main.py` - FastAPI application with lifespan management
- Dev command: `uvicorn main:app --reload --port 8000`

**Frontend:**
- Dev: `npm run dev` (Vite dev server on port 5173)
- Build: `npm run build` (Vite build with TypeScript compilation)
- Preview: `npm run preview` (Production build preview)

## Database Setup

- Database: `telegram_parser` (PostgreSQL)
- ORM models: `backend/models.py`
- Migrations: `backend/alembic/versions/`
- Init command: `alembic upgrade head`

---

*Stack analysis: 2026-04-27*
