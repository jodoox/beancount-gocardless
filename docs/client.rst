Providers
=========

Provider implementations live under ``beancount_openbanking.providers`` and
normalize external APIs into a common account, balance, and transaction model.

Available providers:

* ``GoCardlessProvider``
* ``EnableBankingProvider``

Shared protocol
---------------

Each provider implements the ``Provider`` protocol:

* ``list_accounts()``
* ``get_balances(account_id)``
* ``get_transactions(account_id, booked_from=None, booked_to=None)``

and the ``LinkManager`` protocol used by the CLI:

* ``list_banks(country=None)``
* ``list_links()``
* ``delete_link(link_id)``

``create_link`` is not part of the protocol: its parameters are
provider-specific (GoCardless takes ``redirect_url``, ``institution_id``,
``reference`` and ``user_language``; Enable Banking takes ``aspsp_name``,
``aspsp_country`` and callback/psu options).

Example
-------

.. code-block:: python

    from beancount_openbanking import GoCardlessProvider

    provider = GoCardlessProvider(
        secret_id="your-secret-id",
        secret_key="your-secret-key",
    )

    accounts = provider.list_accounts()
    balances = provider.get_balances("account-id")
    transactions = provider.get_transactions("account-id")

Reference
---------

.. automodule:: beancount_openbanking.providers.base
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: beancount_openbanking.providers.gocardless
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: beancount_openbanking.providers.enablebanking
   :members:
   :undoc-members:
   :show-inheritance:
