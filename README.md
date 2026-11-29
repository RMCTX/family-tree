# Family tree site

This is a static site for earlier generations of a Chaney family and an O'Shea family. It is meant to be served from the `family-tree` repository on GitHub Pages at:

https://rmctx.github.io/family-tree

The published pages start at the grandparents' generation and go backward. Living people and later generations are left out on purpose. Search engines are asked not to index the site (`noindex` on every page, and a `robots.txt` that disallows all).

## What's in this folder

- `index.html` — home page, with both family sides
- `people/` — an index and one page for each person
- `charts/` — ancestor charts for each side
- `css/` and `js/` — stylesheet and the people-page search
- `robots.txt`
- `build.py` — rebuilds the pages from a local tree export

## How to rebuild after the tree is updated

The raw family-tree export is not kept in this repository. It has later generations and private research notes, so it should stay off GitHub.

1. Copy the latest `family-tree.html` to a local folder outside this repo. The usual working copy lives next to this folder as `family-tree-site-src/family-tree.html`.
2. From this folder, run:

       python3 build.py

   Or point the script at another copy:

       python3 build.py --source /path/to/family-tree.html

3. Look over the home page, a few person pages, and the charts. The script prints how many people were included and excluded.
4. Commit the changed pages and push to the `family-tree` repo when you are ready to publish.

The script does not create the GitHub repository or push anything. Pages are written so that relative links work under `/family-tree/`.

## Privacy rules the build applies

- Only the grandparents' generation and older are included.
- Anyone who may still be living (born after 1926 with no death record, or no usable dates in a recent generation) is left out.
- Social Security numbers, causes of death, street addresses, cemetery plot numbers, vital-record certificate numbers, and private Ancestry or FamilySearch person links are stripped.
- For deaths in 2001 or later, only the year is shown.
- The footer states that living people and recent generations are omitted, and that the site is maintained by the Chaney family. There is no email or phone number on the site.
