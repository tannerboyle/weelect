# Technical SEO setup (weelect.org)

What the site does on its own, and the few one-time steps Bob does by hand. Nothing here changes visible page copy.

## Environment variables (Render → weelect service → Environment)

| Name | Needed? | Value | What it does |
|---|---|---|---|
| `SITE_URL` | Recommended fix | `https://weelect.org` | Base for canonical links, `og:url`, the sitemap and robots.txt. The code now lowercases it anyway, but the stored value should be lowercase too (it is currently uppercase, which also made the shop's CSRF cookie miss its `Secure` flag). Deleting the variable also works: the default is `https://weelect.org`. |
| `GOOGLE_SITE_VERIFICATION` | Only for Search Console's HTML-tag method | the code from Google (the bare code or the whole `<meta ...>` tag both work) | Adds `<meta name="google-site-verification" content="...">` to every page. Unset = no tag. |
| `INDEXNOW_KEY` | Optional | 8–128 letters, digits or dashes | Overrides the committed IndexNow key in `seo.py`. Not needed: the committed key is public by design. |

## Google Search Console (Bob signs in)

1. Go to <https://search.google.com/search-console> and sign in with the Google account that should own the site.
2. **Add property**. Choose **URL prefix** and enter `https://weelect.org/` (lowercase, with the trailing slash).
   (A **Domain** property covers every subdomain and http/https too, but it can only be verified by DNS; see the alternative below.)
3. Under **Other verification methods**, pick **HTML tag**. Copy the code inside `content="..."`.
4. In Render, add `GOOGLE_SITE_VERIFICATION` with that code, then **Save, rebuild and deploy**.
5. When the deploy is live, view the page source of https://weelect.org/ and check the `google-site-verification` line is there, then click **Verify** in Search Console.
6. In Search Console → **Sitemaps**, submit `https://weelect.org/sitemap.xml`.
7. Leave `GOOGLE_SITE_VERIFICATION` set. Google re-checks it, and removing it can un-verify the property.

**Alternative: DNS TXT record at DreamHost.** Choose a **Domain** property for `weelect.org`; Google shows a
`google-site-verification=...` TXT value. In DreamHost → **Websites → Manage Websites → DNS** (or **Domains → Manage
Domains → DNS** for weelect.org), add a custom record: Name blank (the bare domain), Type `TXT`, Value the full
string Google gave. DNS can take up to a few hours; then click **Verify**. No Render change is needed for this route.

Bing Webmaster Tools is already verified with `/BingSiteAuth.xml`. Bing can also import the Search Console property.

## IndexNow (Bing, Yandex, Seznam, Naver; Google does not use it)

* The key file is served at `https://weelect.org/<key>.txt`, where `<key>` is `INDEXNOW_KEY` or the default in `seo.py`.
* After a deploy is **live**, tell IndexNow what changed:

  ```
  python scripts/indexnow_ping.py --since 2026-12-01 --dry-run   # look first
  python scripts/indexnow_ping.py --since 2026-12-01             # pages whose sitemap lastmod is on/after that date
  python scripts/indexnow_ping.py /measures /measures/massachusetts-question-1
  ```

  The script refuses to send anything unless every URL is on `https://weelect.org` and the live site already serves
  the key file, so it cannot ping from a preview or for an undeployed branch. It is never run automatically.

## Sitemap lastmod dates

`/sitemap.xml` gives each URL the newest real date for that page: dates in the data (`last_reviewed`, finance
`as_of`, Get Involved `CHECKED`) and the last commit that changed that page's data item or template, read from
`data/lastmod.json`. After any data or page-copy change, regenerate it in the same PR:

```
python scripts/build_lastmod.py
```

If it is not regenerated, the sitemap falls back to the dates written in the data, so it is never wrong in the
"too new" direction, just possibly older than the real change.

## robots.txt

* Everything is allowed except `/lookup`, `/city-interest`, `/shop/` and the newsletter's form endpoints
  (`/newsletter/subscribe`, `/newsletter/confirm`). The public signup page `/newsletter` is allowed and listed in the sitemap.
* AI and answer-engine crawlers (GPTBot, OAI-SearchBot, ChatGPT-User, ClaudeBot, Claude-SearchBot, PerplexityBot,
  Google-Extended, Applebot-Extended, CCBot and others) are named in the same group as `*`, so they get exactly the same access.

## Structured data (JSON-LD)

* Home page: `Organization` (We Elect, part of Brunner Creative LLC) and `WebSite`.
* `/official/fed/<id>`: `Person` with jobTitle, `memberOf` the U.S. Senate or House (a `GovernmentOrganization` inside
  the United States Congress), party `affiliation` (Democratic / Republican only; others are left out rather than
  guessed), and `sameAs` links already in the congress-legislators data.
* `/official/st/<id>`: `Person`, `memberOf` the state legislature (or the D.C. Council), and the official links.
* `/measures/<id>`: `FAQPage` whose answers are the page's own "What it does", yes/no and cost text.

Check a live page with Google's Rich Results Test (<https://search.google.com/test/rich-results>) or
<https://validator.schema.org/>. Note: Google currently shows FAQ rich results only for well-known government and
health sites, so the FAQ markup mostly helps other search and answer engines read the page.
