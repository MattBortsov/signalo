# Codebase Structure

**Analysis Date:** 2026-04-27

## Directory Layout

```
megaparser-main/
├── backend/                    # FastAPI server + core business logic
│   ├── alembic/               # Database migrations
│   │   ├── versions/          # Migration scripts
│   │   ├── env.py            # Alembic configuration
│   │   └── script.py.mako     # Migration template
│   ├── routers/               # API route handlers
│   │   ├── auth.py           # Authentication endpoints
│   │   ├── channels.py       # Channel management endpoints
│   │   ├── posts.py          # Post CRUD and publishing
│   │   ├── admin.py          # Stats and publish logs
│   │   └── __init__.py
│   ├── main.py               # FastAPI app entry point
│   ├── database.py           # SQLAlchemy async setup
│   ├── models.py             # ORM models
│   ├── config.py             # Settings from .env
│   ├── deps.py               # Dependency injection helpers
│   ├── telegram_client.py    # Telethon wrapper (singleton)
│   ├── bot_publisher.py      # Telegram Bot API integration
│   ├── ai_rewriter.py        # OpenAI integration
│   ├── requirements.txt       # Python dependencies
│   ├── alembic.ini           # Alembic config file
│   └── media/                # Downloaded media files (generated)
│       └── {source_channel_id}/{message_id}/*.jpg|.mp4
│
├── frontend/                   # React 18 + Vite application
│   ├── src/
│   │   ├── pages/            # Route components
│   │   │   ├── Login.tsx     # QR + phone code login
│   │   │   ├── Dashboard.tsx # Main post editor
│   │   │   └── Admin.tsx     # Logs and stats
│   │   ├── components/       # Reusable UI components
│   │   │   ├── Sidebar.tsx   # Channel tree sidebar
│   │   │   ├── PostCard.tsx  # Post preview card
│   │   │   └── PostEditor.tsx # Full-screen post editor
│   │   ├── hooks/            # Custom React hooks
│   │   │   └── useIsMobile.ts # Mobile breakpoint detection
│   │   ├── api/              # HTTP client
│   │   │   └── client.ts     # Axios instance + unwrap helper
│   │   ├── types.ts          # TypeScript interfaces
│   │   ├── App.tsx           # Root router and auth check
│   │   ├── main.tsx          # React.createRoot entry
│   │   └── styles.css        # Global styles (variables, theme)
│   ├── public/               # Static assets
│   ├── index.html            # HTML template
│   ├── vite.config.ts        # Vite bundler config
│   ├── tsconfig.json         # TypeScript config
│   ├── package.json          # Dependencies and scripts
│   └── node_modules/         # npm packages (generated)
│
├── deploy/                    # Deployment configuration
│   └── (Docker or systemd configs if present)
│
├── .planning/                 # GSD planning documents
│   └── codebase/             # Codebase analysis (this directory)
│
├── .git/                      # Git repository
├── .gitignore               # Git ignore patterns
├── CLAUDE.md                # Guidance for Claude Code
├── README.md                # Project overview
└── .env.example             # Environment variables template
```

## Directory Purposes

**backend/:**
- Purpose: FastAPI server providing REST API and orchestrating integrations
- Contains: Route handlers, models, database setup, external service wrappers
- Key files: `main.py` (server), `models.py` (ORM), `database.py` (engine), `config.py` (env)

**backend/routers/:**
- Purpose: API endpoint implementations organized by domain
- Contains: Request handlers, Pydantic request models, route grouping
- Key files: 
  - `auth.py`: Login flows (phone code and QR)
  - `channels.py`: MyChannel and SourceChannel CRUD
  - `posts.py`: Post fetch, rewrite, publish, discard
  - `admin.py`: Statistics and publish logs

**backend/alembic/:**
- Purpose: Database migration tracking and schema versioning
- Contains: Migration scripts and configuration
- Key files: `env.py` (Alembic runtime config), `versions/` (migration .py files)

**frontend/src/:**
- Purpose: React application source code
- Contains: Components, pages, hooks, API client, type definitions
- Key files: `App.tsx` (router setup), `main.tsx` (React root), `types.ts` (TypeScript interfaces)

**frontend/src/pages/:**
- Purpose: Full-page route components
- Contains: Login, Dashboard, Admin pages
- Pattern: Each page receives `onLogout()` callback for auth state management

**frontend/src/components/:**
- Purpose: Reusable UI components
- Contains: Sidebar (channel tree), PostCard (preview), PostEditor (editor overlay)
- Pattern: All components are functional React components with hooks

**frontend/src/api/:**
- Purpose: HTTP client abstraction
- Contains: Axios client, response unwrapping helper
- Key file: `client.ts` → provides `api` client and `unwrap<T>()` helper

## Key File Locations

**Entry Points:**
- `backend/main.py`: Backend server entry point (FastAPI app definition)
- `frontend/src/main.tsx`: Frontend React root (ReactDOM.createRoot)
- `frontend/src/App.tsx`: Frontend router and auth check

**Configuration:**
- `backend/config.py`: Settings class loaded from `.env` (telegram_api_id, telegram_api_hash, etc.)
- `backend/alembic.ini`: Alembic migration config
- `frontend/vite.config.ts`: Vite bundler and dev server config
- `frontend/tsconfig.json`: TypeScript compiler options

**Core Logic:**
- `backend/models.py`: SQLAlchemy ORM models (TelegramSession, MyChannel, SourceChannel, Post, PublishLog)
- `backend/database.py`: Async engine and session factory
- `backend/telegram_client.py`: Telethon client singleton wrapper
- `backend/bot_publisher.py`: Telegram Bot API integration
- `backend/ai_rewriter.py`: OpenAI integration

**API Handlers:**
- `backend/routers/auth.py`: /api/auth/* endpoints (send-code, verify-code, qr-init, qr-check, etc.)
- `backend/routers/channels.py`: /api/channels/* endpoints (CRUD for MyChannel and SourceChannel)
- `backend/routers/posts.py`: /api/posts/* endpoints (fetch, list, rewrite, publish, discard)
- `backend/routers/admin.py`: /api/admin/* endpoints (logs, stats)

**Frontend Pages:**
- `frontend/src/pages/Login.tsx`: Phone code and QR login forms
- `frontend/src/pages/Dashboard.tsx`: Main editor (channel tree + post grid + post editor)
- `frontend/src/pages/Admin.tsx`: Publish logs table and statistics

**Testing:**
- No test files present in current codebase

## Naming Conventions

**Files:**
- Python: snake_case (e.g., `telegram_client.py`, `bot_publisher.py`)
- TypeScript/React: PascalCase for components (e.g., `Dashboard.tsx`, `PostCard.tsx`)
- TypeScript/React: camelCase for utilities and hooks (e.g., `useIsMobile.ts`, `client.ts`)

**Directories:**
- Lowercase with hyphens if multi-word: `routers/`, `frontend/`, `backend/`
- Plural for collections: `routers/`, `components/`, `pages/`, `hooks/`

**Functions & Classes:**
- Python: snake_case (e.g., `init_client()`, `fetch_posts()`, `download_media()`)
- TypeScript: camelCase for functions (e.g., `unwrap()`, `handleLogout()`)
- TypeScript: PascalCase for types and classes (e.g., `MyChannel`, `SourceChannel`)

**Variables:**
- Python: snake_case (e.g., `_client`, `phone_code_hash`, `media_paths`)
- TypeScript: camelCase (e.g., `selectedPost`, `loadingPosts`, `isMobile`)

**Types:**
- TypeScript interfaces: PascalCase (e.g., `MyChannel`, `Post`, `Props`)
- SQLAlchemy models: PascalCase (e.g., `TelegramSession`, `SourceChannel`)

## Where to Add New Code

**New Feature:**
- Identify domain (auth, channels, posts, admin)
- Primary code: Add handler function to appropriate file in `backend/routers/`
- Models: Add ORM class to `backend/models.py` if new entity
- Integrate: Add route to router in `backend/main.py` if creating new router
- Frontend: Add page component to `frontend/src/pages/` if new top-level page, or component to `frontend/src/components/` if reusable

**New Component/Module:**
- UI component: Create `.tsx` file in `frontend/src/components/` with PascalCase name
- Custom hook: Create `.ts` file in `frontend/src/hooks/` with `use` prefix
- API client method: Extend `frontend/src/api/client.ts` or create new service file in `frontend/src/api/`
- Backend service: Create new file in `backend/` (e.g., `backend/pdf_exporter.py`) and import into router handlers

**Utilities:**
- Shared helpers: Python utilities in separate files in `backend/` (follow naming: `tool_name.py`)
- Frontend utilities: Create files in `frontend/src/api/` or `frontend/src/utils/` as needed

**Database Schema Changes:**
- Create new migration: `alembic revision --autogenerate -m "Description"`
- Edit migration file in `backend/alembic/versions/`
- Run: `alembic upgrade head`

## Special Directories

**backend/media/:**
- Purpose: Downloaded media files organized by source channel and message
- Generated: Yes (created on demand during `download_media()`)
- Committed: No (should be in `.gitignore`)
- Cleanup: Manual (no auto-deletion; persists across app restarts)
- Structure: `media/{source_channel_id}/{message_id}/{filename}`
- Access: Served via `/media/{relative_path}` HTTP route

**frontend/node_modules/:**
- Purpose: npm package dependencies
- Generated: Yes (created by `npm install`)
- Committed: No (in `.gitignore`)

**backend/alembic/versions/:**
- Purpose: Individual database migration files
- Generated: Yes (by `alembic revision` command)
- Committed: Yes (part of version control)
- Pattern: Numbered `001_initial.py`, `002_source_channel_prompt.py`, etc.

**.planning/codebase/:**
- Purpose: GSD analysis documents (ARCHITECTURE.md, STRUCTURE.md, etc.)
- Generated: Yes (by Claude mapping tools)
- Committed: Yes (for team reference)

## Import Patterns

**Backend (Python):**
- Relative imports for local modules: `from database import get_db`, `import telegram_client as tc`
- Absolute imports for third-party: `from fastapi import APIRouter, Depends`, `from sqlalchemy import ...`
- Config access: `from config import get_settings` followed by `get_settings()` call

**Frontend (TypeScript):**
- Relative imports: `import { api } from '../api/client'`
- Named exports for types: `import { MyChannel, Post } from '../types'`
- Default export for components: `import Dashboard from '../pages/Dashboard'`
- Axios instance: `import { api, unwrap } from '../api/client'`

---

*Structure analysis: 2026-04-27*
