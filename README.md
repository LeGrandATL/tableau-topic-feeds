# Tableau topic feeds

Unofficial RSS 2.0 feeds for public Tableau Blog posts. [Feed directory](https://legrandatl.github.io/tableau-topic-feeds/)

For a single subscription, use [Tableau Blogs](https://legrandatl.github.io/tableau-topic-feeds/tableau-blogs.xml). It combines the first six pages of [All Stories](https://www.tableau.com/blog/all-stories) with the current Next, Cloud, Server, Desktop, Releases, Public and Community cards. Each article URL appears once and remains its own GUID. The feed directory also offers the six-page listing alone, the seven topics combined and each topic individually.

The generator reads Tableau's displayed date, looking up the article if the listing omits it. Noon UTC stands in for the unspecified time. Each card uses a small JPEG preview hosted on this Pages site, with the full article and original image on Tableau. The same preview appears in Media RSS, RSS enclosures and inline HTML. The alternate tableau.xml address provides a fresh feed for readers that cached the original version. Each reader decides how to show them. This is a rolling index, not a full archive.

## Maintenance

Set GitHub Pages to GitHub Actions. A push to main, a manual run or a six-hour schedule rebuilds the site. If the public repository has no activity for 60 days, GitHub may disable scheduled runs. Re-enable the workflow under Actions if necessary. Failed builds leave the previous deployment in place.

To run locally with Python 3.10+ and curl installed, use a virtual environment and run the following commands. The .cache folder holds resized previews and article date lookups.

```sh
python -m pip install -r requirements.txt
python build.py
```

Only the generated public directory is deployed. Tableau and its authors own their articles and imagery.
