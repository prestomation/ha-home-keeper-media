# Installation

Home Keeper Media is a custom integration that you install from a HACS custom repository.

## What you need

- Home Assistant 2026.1.0 or later.
- [Home Keeper](https://github.com/prestomation/ha-home-keeper#installation), installed and
  set up.
- [HACS](https://hacs.xyz).

## Install with HACS

1. Open **HACS**. With Home Assistant 2026.11 or later, open **Settings → Marketplace**.
2. Open the menu at the top right, and select **Custom repositories**.
3. Enter `https://github.com/prestomation/ha-home-keeper-media` as the repository.
4. Select the type **Integration**, then select **Add**.
5. Search for **Home Keeper Media** and download it.
6. Restart Home Assistant.

You can also [open Home Keeper Media in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=prestomation&repository=ha-home-keeper-media&category=integration).

## Set up the integration

1. Go to **Settings → Devices & services**.
2. Select **Add integration**.
3. Select **Home Keeper Media**, then select **Submit**.

The Home Keeper panel then has a **Media** tab. Open it from the Home Keeper entry in the
sidebar.

If Home Keeper is not ready, the setup stops with 1 of these messages:

| Message | What to do |
|---|---|
| Home Keeper Media needs Home Keeper. | Install Home Keeper. Restart Home Assistant. |
| Add the Home Keeper integration first. | Add the Home Keeper integration. |
| This Home Keeper has no place for the Media tab. | Update Home Keeper. Restart Home Assistant. |

Then add Home Keeper Media again.

If Home Keeper stops after the setup, **Settings → Repairs** shows an issue with the reason.
Your data stays. The dashboard card, the services and the entities still work. The **Media**
tab comes back when Home Keeper is ready.

## Options

Home Keeper Media uses the language and the currency of Home Assistant.

The title search for movies is optional. To turn it on, add your own TMDB token. See
[movie lookup](../media/movie-lookup.md#get-an-api-key).

## Update

1. Open **HACS**, or **Settings → Marketplace**.
2. Download the new version of **Home Keeper Media**.
3. Restart Home Assistant.

Your data stays. The **Settings** page of the **Media** tab shows the version under
**About**.

## Remove the integration

**Export your data first if you want to keep it.** See
[import and export](../media/import-export.md#export-your-data).

1. Go to **Settings → Devices & services → Home Keeper Media**.
2. Open the menu of the entry, and select **Delete**.
3. Remove **Home Keeper Media** in HACS.
4. Restart Home Assistant.

The removal of the entry deletes these things:

- The data and the posters of Home Keeper Media.
- Its loan tasks in Home Keeper.

Home Keeper Library keeps its books and its places.

The data is in `.storage/home_keeper_media`, and the posters are in
`.storage/home_keeper_media_posters/`. Each backup of Home Assistant has both. If Home Keeper
Media cannot read the data file at the removal, it keeps the file under a new name. The log
of Home Assistant shows the path.
