# Frontend

React, TypeScript and Vite. Three pages: `index.html` (website and booking), `careers.html` and
`app.html` (demo logins).

```bash
npm ci
npm run dev     # opens the site on this computer, with data from the live demo API
npm run build   # type check, then writes dist/ for Terraform to upload
npm run preview # opens the built site, exactly as it will go live
npm run types   # after a change to docs/openapi.yaml
```

- `src/api.ts` is the only place that talks to the API. Its types come from the API contract.
- `src/call.ts` runs a voice call: microphone and speaker in the browser, straight to Google with a one-time pass.
- `src/dash/` holds the dashboards; `src/app.tsx` decides which tabs a role sees. The API enforces the real limits.
- `src/room.js` draws the 3D clinic. It loads after the text, and the page works without it.
- Liquid glass bends the background in Chromium; other browsers get a frosted fallback.
- `prefers-reduced-motion` turns the scroll animation off.
- Fonts and libraries are served from our own site, so the page contacts no third party, except
  Google during a voice call.
