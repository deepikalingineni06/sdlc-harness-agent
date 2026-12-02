.PHONY: install test demo run

install:
	pip install -e ".[dev]"

test:
	pytest -q

# Non-interactive demo: both gates are answered yes.
demo:
	python -m sdlc_harness --requirement samples/requirement.md --yes

# Interactive: you are asked to approve the HLD and then the tickets.
run:
	python -m sdlc_harness --requirement samples/requirement.md
