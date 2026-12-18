# Vendored files

Served from the app itself because the Content-Security-Policy allows only `'self'`. Downloaded
2026-12-04 from the projects' official GitHub releases; only the files listed here were kept.

| Release archive | URL | Archive SHA-256 |
|---|---|---|
| bootstrap-5.3.9-dist.zip | https://github.com/twbs/bootstrap/releases/download/v5.3.9/bootstrap-5.3.9-dist.zip | 13f7bb777406d87cfd4f34cf285aa586db085db526e1669594d0954c4b119259 (matches GitHub's published digest) |

| File (under `static/`) | From | SHA-256 |
|---|---|---|
| vendor/bootstrap/bootstrap.min.css | bootstrap dist `css/` | 9caac977a0af0c2229abd397eee3345899c4020da2a1a0b711c1cc543fe3719d |
| vendor/bootstrap/bootstrap.bundle.min.js | bootstrap dist `js/` | 4ad2ad30a7df1fa0a615c4cfeb1aeffbe92019a8dff0262c99464acbd56dca5c |
| vendor/bootstrap/LICENSE | MIT text, as named in the CSS header (the dist archive ships none) | — |

## Fonts

Downloaded 2026-12-18 from the npm registry (Fontsource builds of the Google Fonts files). Each tarball matched the
registry's published `sha512` integrity before the two files below were taken from it. Licence: SIL Open Font
License 1.1 (text in `vendor/fonts/OFL-*.txt`, the package's own `LICENSE`).

| Package tarball | URL | Tarball SHA-256 |
|---|---|---|
| @fontsource-variable/inter 5.3.2 | https://registry.npmjs.org/@fontsource-variable/inter/-/inter-5.3.2.tgz | 3f4591ec7f7cf1763ce7afb6dc8c4c351ae7c942f18ec344491acb231b27a409 |
| @fontsource-variable/space-grotesk 5.3.1 | https://registry.npmjs.org/@fontsource-variable/space-grotesk/-/space-grotesk-5.3.1.tgz | 8f21672d900221b9cdb50aeadbe1d8d29009c3008e66afae066fb49e69d98616 |

| File (under `static/`) | From | SHA-256 |
|---|---|---|
| vendor/fonts/inter-latin-wght-normal.woff2 | inter `files/` | 7607354f1c7c3affaa83d5efbc70b35528d5f4a9d2976f5537c21a5ffc9caa90 |
| vendor/fonts/space-grotesk-latin-wght-normal.woff2 | space-grotesk `files/` | 0640890476fc1198ab4de571fb658de443c4d85b66466ec09534a8737ab1ce9d |
| vendor/fonts/OFL-Inter.txt | inter `LICENSE` | 3b0a5fca3d17942cde889069889dedbbbd075e9b599968c82a95f4d944e9b345 |
| vendor/fonts/OFL-SpaceGrotesk.txt | space-grotesk `LICENSE` | 18a4de52385f6b988782639d5d0cc1326e5a8c2de9a7f01d7b20d9aedcc60943 |
