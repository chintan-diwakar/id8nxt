.PHONY: run review eval bench test
run review:
	uv run python -m id8nxt $@
eval bench:
	uv run python -m id8nxt.evaluate $@
test:
	uv run ruff check
	uv run pytest -q
	uv run python -m id8nxt.evaluate eval
