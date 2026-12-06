.PHONY: run serve local test bench
run:    ## build the image and run the end-to-end demo on the sample data (exits)
	docker build -t yubi-bond . && docker run --rm yubi-bond
serve:  ## HTTP API + dashboard on http://localhost:8000
	docker build -t yubi-bond . && docker run --rm -p 8000:8000 yubi-bond serve
local:  ## same demo without Docker (venv + pinned deps + tests)
	./run.sh
test:
	python -m pytest -q
bench:
	python -m scripts.benchmark
