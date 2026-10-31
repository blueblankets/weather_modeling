# Protocol Erratum

Before task #38 was registered, searches for IEM API documentation returned result snippets containing current solar observations from several sites. Those snippets were visible during source discovery and led to the idea of checking IEM's station API. Their values and timestamps were not used; every surfaced site ID is enumerated as excluded in the registration. The eight network stations used in this experiment were selected only from the post-registration GeoJSON responses, and each was queried at most once through the latest-record API.
