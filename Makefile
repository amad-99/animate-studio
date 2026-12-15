.PHONY: install test typecheck preview render doctor self-test hybrid-test

install:
	py -3 scripts/dev.py install

test:
	py -3 -m pytest -v

typecheck:
	cd studio && npm run typecheck

preview:
	py -3 scripts/dev.py preview

render:
	py -3 scripts/dev.py render --output outputs/dev_render.mp4

doctor:
	py -3 scripts/cli.py --doctor

self-test:
	py -3 scripts/cli.py --self-test --quick --keep

hybrid-test:
	py -3 -m pytest -v tests/test_hybrid_bridge.py tests/test_studio_v21.py tests/test_sakuga.py
