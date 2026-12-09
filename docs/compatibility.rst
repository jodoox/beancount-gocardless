Compatibility
=============

Naming
------

Names are stable; no rename is planned.

* PyPI distribution: ``beancount-gocardless``
* Python package: ``beancount_openbanking``
* Primary multi-provider CLI: ``beancount-openbanking``
* Dedicated GoCardless helper CLI: ``beancount-gocardless``
* Dedicated Enable Banking helper CLI: ``beancount-enablebanking``

The legacy ``beancount_gocardless`` package remains available as a thin shim
re-exporting the GoCardless importer, client, and models, including the
historic ``GoCardLess*`` class spellings.
