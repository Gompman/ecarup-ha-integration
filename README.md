# eCarUp for Home Assistant

Home Assistant custom integration for the eCarUp Public API. It retrieves the charging stations linked to an eCarUp account and provides energy, revenue, the latest charging session, and the status of each connector.

> According to the [eCarUp Wiki](https://sites.google.com/smart-me.com/ecarup-wiki/funktionen/ecarup-api), access to the eCarUp API requires a Premium licence. The OAuth client needs at least the `user.read` and `device.read` permissions.

## Installation

[![Open your Home Assistant instance and open this repository in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Gompman&repository=ecarup-ha-integration&category=integration)

### Manual installation

1. Copy `custom_components/ecarup` to `<config>/custom_components/ecarup`.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and select **eCarUp**.
4. Enter your client ID and client secret.

### HACS

Add this repository to [HACS as a custom repository](https://www.hacs.xyz/docs/faq/custom_repositories/) with the category **Integration**. After downloading it, restart Home Assistant and set up the integration through the UI.

## OAuth credentials

Create an API client using the Client Credentials flow in the [smart-me web portal](https://api.smart-me.com/oauth/login), with the `user.read` and `device.read` permissions. The integration uses the OAuth Client Credentials flow with the smart-me Identity Server and stores the credentials in a Home Assistant config entry—not in YAML or in the repository. Never share credentials in issues, logs, or commits. If credentials expire or are rotated, Home Assistant will request new credentials through **Re-authenticate**; existing devices and entity IDs are retained.

## Entities

The integration creates the following entities for each charging station:

- **Total energy** and **Total earnings**: Cumulative totals. Energy uses the higher complete connector meter or charging-history total (to tolerate meter resets); earnings sum station-owner earnings in the API currency.
- **Energy this month** and **Earnings this month**: Sums of charging sessions whose start time is in the current local calendar month. Earnings combine the station owner's energy, time, and penalty earnings, with the API currency as the unit. Monthly totals remain unavailable until history backfill is complete, and are also unavailable when the history limit truncates results, to avoid presenting a partial amount as a complete monthly total.
- **Last charging energy** and **Last charging earnings**: Energy and station-owner earnings from the newest charging session. The earnings sensor uses the session's API currency.

The integration updates data every five minutes. On the first run, history is fetched in small batches of five pages and cached in Home Assistant storage. Subsequent updates fetch only the newest pages, stopping at the first already-cached session; the cursor and history are retained across restarts. History retrieval is capped at 100 pages for the initial backfill and 20 pages per subsequent update. Monthly totals remain unknown until the backfill finishes; if the page limit truncates the history, they remain unknown rather than showing a partial total. Cached history contains only the start time, energy, owner earnings, and internal session ID needed by the sensors. Identifying driver fields and signed payloads are not stored. Home Assistant Recorder stores state changes according to its own configuration.

If the station or history endpoint fails, the affected entities are marked unavailable. Sanitised diagnostic data for support cases can be downloaded from **Settings → Devices & services → eCarUp → Download diagnostics**. Credentials, driver identifiers, and coordinates are removed from diagnostics.

## Removing the integration

Remove the config entry from **Settings → Devices & services → eCarUp → ⋮ → Delete**. Home Assistant removes the associated devices and entities. The locally stored history may remain as an integration-specific storage file after removal.

## Integration images

Home Assistant 2026.3 and later use the local `brand/icon.png` and `brand/logo.png` files. The wide eCarUp logo is used on the integration details page. If it does not appear, update or restart Home Assistant and perform a hard refresh of the browser cache.

## Development

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
ruff check custom_components tests
pytest
```

## API specification

`assets/ecarup-openapi.json` is the downloaded OpenAPI specification for the [eCarUp Public API](https://public-api.ecarup.com/swagger/index.html). It is maintained by the upstream provider and can be updated with `scripts/update_openapi.sh`.

The files `assets/stations.json`, `assets/stations_id.json`, `assets/ActiveChargingProtoService.json`, and `assets/response body.json` are sample responses from the eCarUp API. Personally identifying values, such as driver identifiers, e-mail addresses, station coordinates, account IDs, and pagination cursors, have been replaced with synthetic sample values before publication.

## Brand assets

The official eCarUp brand assets are in `custom_components/ecarup/brand/`. The round logo is used as the icon, and the wide logo is used as the integration logo. Sources: [icon from the eCarUp website](https://web.ecarup.com/wp-content/uploads/2020/02/eCarUp-Logo_rund_blauaufweiss.png) and [wide logo from the eCarUp Wiki](https://sites.google.com/sitesv-images-rt/APXyLQcpI8gapDC12LDXweGkslatZDiTMBr5TesnPTaeOQRUol78KZL478Td51mCOX2k1YtBF_NHyqq9M4v2mZR_z1voJqm0aYAEBaaeESwwHfivQR7XNJr1MMD7omArTjsxe39kt6e60koEweAYDyiTeDhfD82MwsvUL98OletDeaMSRQ2tqzp4ANZY5YR6=w16383).

## Links

- [eCarUp API Swagger UI](https://public-api.ecarup.com/swagger/index.html)
- [eCarUp API Wiki](https://sites.google.com/smart-me.com/ecarup-wiki/funktionen/ecarup-api)
- [Official eCarUp API examples](https://github.com/eCarUp/ecarup-api-examples)
- [HACS custom repository documentation](https://www.hacs.xyz/docs/faq/custom_repositories/)
- [smart-me web portal](https://api.smart-me.com/oauth/login)
