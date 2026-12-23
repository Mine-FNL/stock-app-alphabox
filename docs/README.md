# docs: the app, the owner's views, and how the work is done

These files are written so that another LLM, or a new developer, can pick up this project cold: rebuild it, carry on the work,
and make the choices the owner would make. Give them to the model in this order.

| File | What it holds | Read it when |
|---|---|---|
| [product.md](product.md) | What the app is for and every page and screen it has, feature by feature | You need to know what exists, or to rebuild it |
| [owner-preferences.md](owner-preferences.md) | The owner's decisions and opinions on each part of the app, with the date and the words used, plus open questions | Before any choice the owner hasn't made yet |
| [architecture.md](architecture.md) | Data sources, the pipeline from raw files to pages, hosting, the API, the limits and why each choice was made | Before changing data, builds or deploys |
| [working-here.md](working-here.md) | How the work is actually done: the kinds of tasks, a recipe for each, the checks, and working beside other sessions | Before doing any task |

The repository's own `README.md` covers setup and every command, and `CLAUDE.md` holds the hard rules for agents. These docs
repeat only what's needed to stand alone; where they and `CLAUDE.md` differ, `CLAUDE.md` wins.

**Not in here, on purpose:** keys, passwords, the owner's email address and the trading server's address. Each lives in its own
secret store (GitHub Actions secrets, Worker secrets, the shell environment, `~/.ssh/config`) and must stay there.

Written 2026-12-23, from the repository, its history, and the owner's own messages in the Claude sessions that built it
(18 to 23 December 2026). Update them in the same commit as a change they describe.
