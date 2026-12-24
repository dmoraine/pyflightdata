Installation
============

The best way to install pyflightdata is via pip

.. code-block :: bash

    pip uninstall pyflightdata pyflightdata2
    pip install pyflightdata2

The first command removes the original package, which provides the same ``pyflightdata`` module.

The dependencies will also be installed, however there have been issues with lxml.
You might need to install that separately and resolve installation issues. lxml is used
to parse the HTML pages of the site.
