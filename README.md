# Code Exam Trainer

Code Exam Trainer is a local PyQt6 study tool for practicing oral exam explanations of a programming project. It scans source files, turns meaningful lines and blocks into questions, shows focused code context, tracks coverage per project, and can optionally ask Gemini to evaluate your explanation.

## Run on Windows

1. Open this folder:

   ```bat
   code_exam_trainer
   ```

2. Double-click `run.bat`.

The script creates `.venv`, repairs/rebuilds it if its local `pip` is broken, installs `requirements.txt`, and starts the app. It intentionally does not upgrade `pip`, because Windows can lock pip's own files during self-upgrade.

## Run Manually

```bat
cd code_exam_trainer
py -m venv .venv
.venv\Scripts\python.exe -m ensurepip --upgrade
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

If an existing virtual environment has a broken `pip`, rebuild only this app's local environment:

```bat
cd code_exam_trainer
py -m venv --clear .venv
run.bat
```

If Windows reports that a file in `.venv` is being used by another process, close other terminals or Python processes that are using this folder. If it still happens, delete only `code_exam_trainer\.venv` and run `run.bat` again.

## Selecting Client or Server

On startup, select the project root folder. For this project, that is the folder containing `client` and `server`.

Targets:

- `Client` scans `client/src`.
- `Server` first scans `server/alpina/src`.

If `server/alpina/src` is missing, the app warns you and asks whether to manually select a folder, scan `server/alpina` as a fallback, or cancel. It does not silently fall back.

## Study Modes

`Random mode` chooses questions from the candidate pool. Files are weighted by `sqrt(number of meaningful lines)`, so bigger files appear more often without one giant file taking over the session.

CSS and SCSS files have a lower random-mode weight than code files, so resets and styling rules should appear less often than JavaScript, Java, HTML, and other logic-heavy files.

`Full coverage mode` asks never-asked candidates first and does not repeat a candidate until all meaningful candidates for the selected project and target have been asked. Progress is saved after each submitted answer.

Full coverage prioritizes logic/source files before CSS and SCSS, while still eventually covering CSS so the project coverage remains complete.

`Review mode` focuses on candidates marked for review and candidates with AI scores at or below the low-score threshold. The default threshold is `6/10`.

Gemini is also instructed to return `review_again: true` for scores lower than `5/10` or when a major concept is missing. The app stores that in progress and includes those questions in Review mode.

## Question Context Controls

The code pane starts with a focused snippet around the selected line.

- `Show full file` loads the whole source file into the code pane and jumps to the selected line, so you can scroll up or down to inspect callers, variables, surrounding functions, and related context.
- `Show snippet` switches back to the focused question snippet.
- `Open in IDE` opens the source file. If the VS Code `code` command is available on PATH, it opens directly at the selected line.
- `Show suggested answer/context` keeps using the smaller exam-focused context and checklist.

`Dark mode` is available in the settings panel. In light mode, confirmed mark buttons use a green accent. In dark mode, confirmed mark buttons use a purple accent.

`Mark as known` and `Mark for review` immediately save to local progress and count the current question as handled for coverage, even if you did not submit a typed answer first.

## Progress

Progress is stored locally in `study_progress.json`. It is namespaced by project fingerprint and target, so these are separate:

- Project A client
- Project A server
- Project B client
- Project B server

The app can reset progress for the current project and target, or reset all saved progress with confirmation.

Stored progress includes asked question IDs, known/review markers, AI scores, short answer history previews, coverage state, last session date, last selected model, and non-sensitive settings. The Gemini API key is not stored in progress.

## AI Evaluation

AI evaluation is optional. Offline mode works without an API key.

The default provider is Gemini, and the default Gemini model is explicitly set to:

```text
gemini-2.5-flash-lite
```

The provider dropdown supports:

- `Gemini`
- `DeepSeek`

The model dropdown changes by provider and is editable for custom model names.

Gemini model options:

- `gemini-2.5-flash-lite`
- `gemini-2.5-flash`
- `gemini-2.5-pro`

DeepSeek model options:

- `deepseek-v4-flash`
- `deepseek-v4-pro`
- `deepseek-chat`
- `deepseek-reasoner`

DeepSeek is called through its OpenAI-compatible chat completions API. The default DeepSeek model is `deepseek-v4-flash`. `deepseek-chat` and `deepseek-reasoner` are kept in the dropdown for compatibility, but DeepSeek marks them as legacy model names that map to `deepseek-v4-flash` modes.

The app does not use automatic model selection or `latest` aliases by default.

The evaluator sends only:

- relative file path
- selected line number
- selected line
- 5 to 15 lines of surrounding context
- detected enclosing block when available
- your explanation

It never sends the full project for a normal question.

## API Key Setup

Copy `.env.example` to `.env` and replace `your_key_here`:

```text
AI_PROVIDER=Gemini
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.5-flash-lite
DEEPSEEK_API_KEY=your_deepseek_key_here
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

You can also paste a key into the app settings for the current session, or set environment variables directly.

Supported key variables:

- `GEMINI_API_KEY`
- `DEEPSEEK_API_KEY`

Cost and safety notes:

- Paid API usage may incur costs.
- DeepSeek prompts may be used for training unless you opt out in DeepSeek settings.
- Do not commit `.env`.
- Do not paste the key into GitHub.
- Do not share screenshots containing the full key.
- Disable AI evaluation for free offline practice.

## Block Detection

Tree-sitter is intentionally skipped for this MVP to keep Windows installation simple. The app uses a built-in fallback detector:

- brace-based detection for JavaScript, TypeScript, JSX, TSX, Java, C#, CSS, and SCSS
- indentation-based detection for Python
- basic HTML/JSX tag context

The detector is not compiler-perfect, but it is designed to find useful oral-exam context such as functions, classes, components, route handlers, loops, conditionals, callbacks, and exception handling blocks.

## What Gets Asked

The scanner includes useful source files such as `.js`, `.jsx`, `.ts`, `.tsx`, `.py`, `.java`, `.cs`, `.html`, `.css`, `.scss`, and useful `.json` config files.

It excludes common generated or irrelevant folders and files such as `node_modules`, `.git`, `dist`, `build`, `.next`, `coverage`, `.venv`, `target`, lockfiles, minified files, binaries, images, and media.

It ignores empty lines, comment-only lines, pure formatting lines, obvious closing tags, and trivial imports. It prefers code involving functions, classes, components, hooks, event handlers, API/database calls, routing, validation, auth, state changes, conditionals, loops, async behavior, returned values, and important configuration.
