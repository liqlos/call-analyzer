# Contributing

Thanks for considering a contribution. The project is small, so the process is light.

## Getting started

Follow the [Development section](README.md#development) in the README to run the backend and frontend locally. Docker Compose is enough if you only want to try the app.

## Before opening a PR

- `ruff check backend scripts` — lint gate used by CI
- `npm run lint && npm run build` inside `frontend/`
- Keep PRs focused: one feature or fix per PR
- Update the README when you change setup steps, endpoints, or environment variables

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `chore:`, ...).

## Reporting bugs

Open an issue with the bug report template and attach relevant `docker compose logs api` output. For setup questions, prefer [Discussions](https://github.com/liqlos/call-analyzer/discussions).

## License

By contributing you agree that your contributions are licensed under the [MIT License](LICENSE).
