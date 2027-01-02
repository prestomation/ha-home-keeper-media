# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/prestomation/ha-home-keeper-media/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                                               |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|------------------------------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| custom\_components/home\_keeper\_media/\_\_init\_\_.py             |       85 |        0 |       12 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/api\_surface.py             |       20 |        0 |        0 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/config\_flow.py             |       13 |        0 |        4 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/const.py                    |       19 |        0 |        0 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/\_\_init\_\_.py        |        0 |        0 |        0 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/document.py            |       65 |        0 |       36 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/fields.py              |      128 |        0 |       56 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/loan\_tasks.py         |      127 |        0 |       60 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/lookup.py              |       58 |        0 |       10 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/models.py              |       79 |        0 |       14 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/places.py              |      121 |        0 |       44 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/projections.py         |      129 |        0 |       38 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/rules.py               |      127 |        0 |       50 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/scan.py                |       69 |        0 |       24 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/schedule.py            |       34 |        0 |        2 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/transfer.py            |      333 |        0 |      124 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/transitions.py         |      440 |        0 |      146 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/core/up\_next.py            |       24 |        2 |        6 |        1 |     90% |     26-27 |
| custom\_components/home\_keeper\_media/core/wishlist.py            |      171 |        0 |       66 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/diagnostics.py              |        9 |        0 |        0 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/entity.py                   |       73 |        0 |       10 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/home\_keeper.py             |       64 |        0 |       18 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/library.py                  |      147 |        2 |       40 |        1 |     98% |  192, 236 |
| custom\_components/home\_keeper\_media/loan\_sync.py               |      152 |        3 |       40 |        3 |     97% |134-\>exit, 140, 175, 184, 227-\>exit |
| custom\_components/home\_keeper\_media/media\_source.py            |       13 |        0 |        2 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/people.py                   |       25 |        0 |        2 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/runner.py                   |       60 |        1 |        6 |        0 |     98% |       100 |
| custom\_components/home\_keeper\_media/runtime.py                  |       22 |        0 |        2 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/scan\_calls.py              |       58 |        0 |        2 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/scan\_form.py               |        4 |        0 |        0 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/scan\_kit/\_\_init\_\_.py   |        0 |        0 |        0 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/scan\_kit/ai.py             |       98 |       13 |       28 |        9 |     83% |81, 86, 105-106, 117, 119, 151, 153, 175, 177, 180, 182, 203 |
| custom\_components/home\_keeper\_media/scan\_kit/checked\_store.py |       24 |        0 |        2 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/scan\_kit/extract.py        |      119 |       13 |       28 |        8 |     84% |105, 107, 129-\>131, 152, 168-169, 177-181, 200, 228, 238 |
| custom\_components/home\_keeper\_media/scan\_kit/files.py          |      108 |        6 |       24 |        4 |     92% |64, 187, 189, 192, 195-196 |
| custom\_components/home\_keeper\_media/scan\_kit/jpeg.py           |       49 |       16 |       12 |        4 |     64% |43, 45, 51-52, 63, 74-85 |
| custom\_components/home\_keeper\_media/scan\_kit/photos.py         |       14 |        1 |        0 |        0 |     93% |        38 |
| custom\_components/home\_keeper\_media/scan\_kit/proposal.py       |       36 |        3 |       10 |        1 |     91% | 80, 88-89 |
| custom\_components/home\_keeper\_media/scan\_kit/queue.py          |      370 |       18 |      138 |       16 |     93% |193, 205, 274, 320, 339, 354, 356, 358, 382, 387, 419, 434, 660, 671, 679, 681, 684, 686 |
| custom\_components/home\_keeper\_media/scan\_kit/readers.py        |       47 |        1 |       10 |        1 |     96% |        89 |
| custom\_components/home\_keeper\_media/scan\_kit/runner.py         |      135 |       14 |       30 |        4 |     89% |63, 79-\>81, 119, 144-147, 160-161, 188-189, 203-207 |
| custom\_components/home\_keeper\_media/scan\_kit/store.py          |       39 |        3 |        8 |        1 |     91% |80-81, 111 |
| custom\_components/home\_keeper\_media/scan\_kit/view.py           |       37 |        0 |        8 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/scan\_rows.py               |      115 |        0 |       34 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/scans.py                    |      319 |        4 |       56 |        2 |     98% |162, 430-431, 630 |
| custom\_components/home\_keeper\_media/sensor.py                   |       64 |        0 |        0 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/services.py                 |      238 |        0 |       44 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/shelf\_items.py             |       52 |       16 |        8 |        0 |     63% |58-71, 74, 78-80, 84-87 |
| custom\_components/home\_keeper\_media/store.py                    |      107 |        0 |       16 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/texts.py                    |        8 |        0 |        0 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/todo.py                     |       75 |        0 |       10 |        0 |    100% |           |
| custom\_components/home\_keeper\_media/websocket\_api.py           |       92 |        3 |        8 |        0 |     97% |   183-185 |
| custom\_components/home\_keeper\_media/wishlist\_sync.py           |      160 |        5 |       36 |        2 |     96% |123-\>120, 181, 194, 228-230 |
| **TOTAL**                                                          | **4975** |  **124** | **1324** |   **57** | **97%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/prestomation/ha-home-keeper-media/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/prestomation/ha-home-keeper-media/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/prestomation/ha-home-keeper-media/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/prestomation/ha-home-keeper-media/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2Fprestomation%2Fha-home-keeper-media%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/prestomation/ha-home-keeper-media/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.