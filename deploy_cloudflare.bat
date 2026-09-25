@echo off
setlocal
cd /d "C:\Users\bsul\Documents\weighted_ad"

:: ---------------------------------------------------------------------------
:: Deploy web\ to Cloudflare Pages.
:: Uses wrangler's stored login (run `wrangler login` once, as brad@alphaquery.net).
:: Strips the Netlify CLI's .netlify cache first (it can exceed Pages' 20k-file
:: limit and is not part of the actual site).
:: ---------------------------------------------------------------------------
set WRANGLER=C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd
set CF_PROJECT=alphaquery-research

if exist web\.netlify rmdir /s /q web\.netlify

echo Deploying web\ to Cloudflare Pages project "%CF_PROJECT%" ...
"%WRANGLER%" pages deploy web --project-name=%CF_PROJECT% --branch=main --commit-dirty=true
echo Done (exit code %errorlevel%).
