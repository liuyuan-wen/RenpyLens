# Current text subscriber

Record completed visible dialogue once per display.

```sh
python -m renpylens_sdk check .
python -m renpylens_sdk test .
python -m renpylens_sdk doctor .
python -m renpylens_sdk dev . --watch
python -m renpylens_sdk package . ../dist/current-text.zip
```

Start RenpyLens before doctor/dev. Set --config-dir if using a separate profile.
