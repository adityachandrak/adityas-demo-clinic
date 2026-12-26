# Phase 10: presenting it

Only files of the website and the repository change, so this phase goes live through GitHub: merge, approve, done.

- `frontend/about.html`: how the demo works, with the API's answer time measured in the visitor's own browser.
- `frontend/public/social.jpg` (1200 by 627) and the `og:` tags in each page: the card that LinkedIn shows for a link.
  The address of the image is written out in full, because link previews ignore relative ones.
- The clinic pages stay out of search engines (`noindex`), so nobody looking for a dentist lands on a demo. The page about
  the project may be found.

After a change to the preview, LinkedIn keeps the old card for days. Its Post Inspector fetches the page again.
