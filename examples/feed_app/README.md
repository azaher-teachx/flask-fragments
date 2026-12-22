# Meme feed

A small Flask app that uses flask-fragments the way MemeBank's home page and like button do: one route serves the first page and later slices, and the like control is a normal form that `fx.js` swaps in place.

From the repository root:

```bash
pip install -e ".[dev]"
python examples/feed_app/app.py
```

Open http://127.0.0.1:5000/. Scroll to load more memes. Liking a meme asks you to log in, then replaces the button and the "Your likes" total. With JavaScript disabled the same links and forms still submit.

`/lab` is a protocol bench: script tags in a fragment must not run, confirms can cancel a request, and a second request aborts the one already in flight for that target.
