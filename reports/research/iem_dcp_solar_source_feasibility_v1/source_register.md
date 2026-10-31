# IEM Source Register

| Source | Capture | Result and scope |
|---|---|---|
| [IEM API and service terms](https://www.mesonet.agron.iastate.edu/api/) | One documentation-page read before data requests. | Says the services may be used for lawful purposes, including commercial use; lists metadata and observation services. |
| [IEM Network GeoJSON documentation](https://www.mesonet.agron.iastate.edu/geojson/network.py?help=) | One documentation-page read before data requests. | Describes a GeoJSON station list by network; supports mapping coordinates. |
| [IEM Current Obs documentation](https://www.mesonet.agron.iastate.edu/json/current.py?help=) | One documentation-page read before data requests. | Describes the latest observation for one specified site/network pair; chosen to avoid the multi-row current.php page. |
| Eight state DCP GeoJSON endpoints | One request each for GA_DCP, TX_DCP, MA_DCP, CO_DCP, CA_DCP, LA_DCP, AZ_DCP, and WA_DCP. | Each returned HTTP 200. Used only to choose the nearest listed station to the corresponding frozen airport. |
| Eight IEM Current Obs JSON endpoints | One request each for the eight nearest stations selected from those network files. | Each returned HTTP 200. No response contained a usable `RW` field. The hourly shortwave field was null for all eight. See the per-response hashes and valid times in `source_receipt.json`. |

## Pre-registration search-result quarantine

The following station IDs appeared in live observation snippets during web discovery before task registration. They were explicitly excluded from metadata-driven selection and from all current-record requests:

`CO_DCP/BAWC2`, `NE_DCP/MTRN1`, `CO_DCP/AENC2`, `CA_DCP/PDSC1`, `IA_DCP/BKTI4`, `CA_DCP/SLIC1`, `MT_DCP/SBYM8`, `AZ_DCP/PGEA3`, `ID_DCP/MOOI1`, `PR_DCP/CSAP4`, `WY_DCP/ECEW4`, `ME_DCP/MWRM1`, `WY_DCP/YLAW4`, and `WY_DCP/EGLW4`.

No observation values, timestamps, or distances from these snippets enter the registered result.
