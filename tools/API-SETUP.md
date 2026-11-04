# Image Generation Setup

How to authenticate the image generation used in stage 04. Two backends are wired up, and
`image_generation.backend` in `tools/config/brand.json` decides which is used. The default
`auto` picks whichever credentials it can find, and prefers a service account.

## Diagnose first

```bash
tools/py tools/scripts/check_api.py
```

That prints which backend will be used and why, whether the credentials are the right
kind, whether authentication succeeds, and which image models the project can reach. It
never prints a key or a private key. Run it before changing anything.

## Path A: service account against Vertex AI (verified working)

This is the configuration that is currently set up and tested.

1. Create a service account key in Cloud Console: IAM and Admin, Service Accounts, pick or
   create an account, Keys, Add key, Create new key, JSON.
2. The file must contain `"type": "service_account"`. An OAuth client secret, or a file
   produced by `gcloud auth application-default login`, will not work. The tool detects
   both and tells you which one you have.
3. Put it somewhere safe. **Outside the workspace is better**, for example
   `~/.config/oak-and-wonder/service-account.json`, because Downloads gets cleaned out.
4. Grant the account the **Vertex AI User** role (`roles/aiplatform.user`) on the project.
5. Point the config at it:

```json
"vertex": {
  "credentials_path": "/absolute/path/to/service-account.json",
  "project": null,
  "location": "global"
}
```

`project` is read from the JSON when it is null.

### Three findings that are not guessable

Each of these was established by testing, and each produces a misleading error.

| Finding | What happens if you get it wrong |
|---------|----------------------------------|
| `location` must be `global`, never a region | With `us-central1` the models API returns `404 NOT_FOUND` for every image model, even though `check_api.py` lists them as available in that location. This looks like a permissions problem and is not one. |
| Vertex uses the models API, not the Interactions API | The Interactions API rejects these image models outright with `Unsupported model interaction: <model>`. The tool tries the models API first on Vertex and falls back automatically, so this is handled, but it is why the fallback exists. |
| The model name is the same on both backends | `gemini-nano-banana-2.1` works on Vertex. Most Vertex models use the underlying name instead, so this one is unusual. |

Also note: the Interactions API on Vertex accepts only `image/jpeg`, not `image/png`, while
the models API returns PNG. Another reason the models API is preferred there.

## Path B: Gemini API key

Put the key in the `.env` file in the **workspace root**, after the equals sign:

```
GEMINI_API_KEY=AIzaSy...your-key-here
```

No quotes, no spaces. The key must start with `AIza`. Get one at
https://aistudio.google.com/apikey.

A key starting with `AQ.` is a **Vertex AI Express** key and will not work against the
Gemini API. Use Path A instead, or create a proper `AIza` key.

You also need the **Generative Language API enabled** on the project, and billing turned
on. A disabled API produces a 403 that reads like a permissions problem.

Why `.env` rather than a shell export: one obvious place, survives new terminals. Both
work, and if both are set the shell value wins.

**A key never goes inside `tools/` or a stage folder.** Those are the workspace's own
files. `.env` sits in the root precisely so it stays separate from everything that gets
read, shared, or committed.

## Reading Google's error codes

Worth knowing, because they point in different directions:

| Error | Means |
|-------|-------|
| `API_KEY_INVALID` | The key itself was not recognised. Wrong key, or copied incompletely. |
| `API_KEY_SERVICE_BLOCKED` | The key was recognised but is not allowed to call that API. A key-type or API-restriction problem, not a wrong key. |
| `404 NOT_FOUND` for a publisher model | Almost always the wrong `location`. Try `global`. |
| `PERMISSION_DENIED` on a service account | Missing IAM role. Grant `roles/aiplatform.user`. |
| `has not been used in project ... before or it is disabled` | The API is not enabled on that project. |

## Costs

Published rates, per image: about $0.034 at 1K, $0.050 at 2K, $0.076 at 4K. A 20 piece
clipart set with matching line art at 2K is about $2.00. `GenerationLog.cost_estimate`
totals this per product. Neither backend has a free tier.

## Verified working configuration

Tested end to end, including inspecting the artwork rather than trusting the file size:

```
backend    vertex (service account)
project    project-01cd48cd-299a-4ab4-af5
location   global
model      gemini-nano-banana-2.1
api        models.generate_content
result     PNG, 1024x1024 at 1K and 1:1, about 11 seconds per image
```

Confirmed: a single image, and a paired color plus line-art set. The color asset came back
as a clean flat illustration and the line-art asset as clean black outlines with no fill,
which is exactly what the visual system requires.

## Security notes

A service account JSON is a **private key**, not an API key. Anyone holding it can act as
that account against the whole project.

- Keep it outside the workspace when you can.
- `.gitignore` already covers `*service-account*.json`, `*-credentials.json`, `.env`, and
  `.venv/`, so dropping one in the workspace by accident cannot get it committed. That is a
  safety net, not a plan.
- If the key is ever exposed, revoke it in Cloud Console, Service Accounts, Keys. Nothing
  needs to be changed in this workspace except the path.
