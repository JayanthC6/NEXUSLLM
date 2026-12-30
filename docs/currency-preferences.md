# Currency display preferences

NexusLLM stores estimated upstream costs in USD. Settings → Display preferences
lets a user select USD, INR, EUR, GBP, JPY, CAD or AUD. This only changes the
presentation of cost estimates. The gateway, provider pricing, PostgreSQL records,
rate limiter, and LLM request payloads are unchanged.

## Reference rates

For a non-USD preference, the browser requests a daily ECB reference rate through
the documented [Frankfurter v2 API](https://frankfurter.dev/). The endpoint is
`https://api.frankfurter.dev/v2/rate/usd/{currency}?providers=ecb`.
The request contains only the currency pair and rate-provider filter, no LLM
prompt, credentials, request logs or token usage.

The frontend validates the base currency, quote currency, numeric rate and rate
date. The rate is cached in TanStack Query for 24 hours within an app session,
with daily refetch and a manual Refresh rate control. The selected currency code
persists in localStorage; rates and prompts are not persisted there. USD requires
no external FX call.

The same dated reference rate is used to display all historical USD amounts,
including daily chart values. These are presentational estimates, not actual
billing or exchange rates applicable on each historical transaction date.
If a rate is loading, invalid, or unavailable, the UI clearly falls back to
original USD amounts and labels. Unknown cost records remain unknown. Recorded
zero costs remain zero, and small nonzero costs retain significant digits.

## Verify locally

1. Start the existing Redis/PostgreSQL containers, FastAPI and Vite.
2. Select INR from Settings → Display preferences. Wait for a valid reference
   rate and rate date to appear.
3. Inspect Overview, Providers, Live Monitoring (expanded buckets), Request Logs
   and Cost & Usage (summary, provider breakdown, chart axes/tooltips and daily
   table). Check that the selected currency and converted numbers agree.
4. Select EUR and then USD. Verify the currency switches consistently and USD
   displays the original cost without requiring an exchange rate.
5. Reload the browser while a non-USD currency is selected; the preference
   should persist. The exchange rate may be requested again after the reload.
6. Temporarily block the FX request using browser developer tools, then refresh
   the rate. Cost displays must fall back to USD with an explicit notice; normal
   gateway generation must continue to work.
7. Verify Playground still retains its state when navigating between pages.
8. Run `npm run build` and `npm run lint` in the frontend directory.

Pure conversion, response validation and mocked FX fetch checks were executed
during the update. These do not replace a full build or verification of actual
network availability from the local browser.
