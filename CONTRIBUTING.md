# Contributing

Thanks for helping. Issues and pull requests are welcome.

## Set up

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest
```

`test_vehicles.py` also needs Node.js for the map simulation tests. Training and benchmark refits need `requirements-dev.txt`.

## Before you open a pull request

- Run `python -m unittest` and make sure every test passes. Add a test for new behaviour.
- Keep changes small and focused, one topic per pull request.
- If a change affects counting, run `python benchmark.py --detector fast` and, if you can, the hand-count check in [ACCURACY.md](ACCURACY.md). Put the before and after numbers in the pull request.
- Don't commit SQLite databases, saved clips, `accuracy/`, logs or `.env` files. `.gitignore` covers these.
- Don't add new footage from the cameras without a clear reason. Clips can show people and plates.

## Using the camera feeds

The feeds belong to the regional governments that run them. When you develop or test, keep the load low: prefer the bundled clips, use `--workers 0` or a small `--workers` value, and don't run `survey.py --refresh` or `collect.py` more than you need. Use the feeds only where you're allowed to.

## License

By contributing you agree that your contribution is licensed under the project's [AGPL-3.0 license](LICENSE).
