.PHONY: install test package

install:
	python3 -m pip install -e .

test:
	python3 -m unittest discover -s tests -v

package:
	python3 -m pip wheel . --no-deps -w dist
