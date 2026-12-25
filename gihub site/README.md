ALI Secrets shop
================

Static storefront files
-----------------------

- `index.html` and `logo.png` live in the repository root (one level up from this folder). `index.html` is the published page and includes the 400 curated product cards. Branch-based Pages and the automation uploader both expect them at the root.
- `archive/products.json` preserves the 2,809 excluded records from the original catalog.
- Product codes and AliExpress affiliate URLs are source identifiers. Do not rewrite them when curating or styling products.

Preview locally
---------------

From the repository root, serve this folder with Python's built-in static server:

    py -m http.server 8080

Open `http://localhost:8080`. Stop the server with Ctrl+C. There is no build step or package install.

Catalog behavior and limits
---------------------------

- Category labels are best-effort suggestions based on product-title keywords. They are not verified product taxonomy; use the original listing to confirm details.
- English and Spanish translate interface text only. Product titles remain in their source wording.
- Source prices are displayed as USD. EUR, GBP, CAD, and AUD use approximate daily rates from Frankfurter's public API. If the request fails or returns invalid data, the other currencies stay unavailable and USD remains selectable. The browser may cache a valid rate for up to 48 hours.
- Final prices, variants, stock, shipping, and product details are determined by AliExpress at the destination link.
- The site has no analytics tag configured. No tracking identifier was available to configure.

SEO and release notes
---------------------

The page has a descriptive title, description, social title/description, semantic headings, image alternatives, and static product markup. A canonical URL, sitemap, robots policy, and absolute social image need the confirmed public domain and hosting setup. Do not invent these values or publish a second locale URL until the hosting/domain structure is known.

Deploy only after checking the preview, affiliate links, product images, and the final public domain. The local preview is not a deployment.
