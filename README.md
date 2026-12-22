# SoLoData 0.2.3

[Start](#start) · [Workflow](#workflow) · [Backups](#project-database-and-backups) · [Models](#models) · [Verification](#verification) · [Русский](README_RU.md)

## Windows updates

If you have 0.2.1 or 0.2.2, back up your projects, close SoLoData and run **SoLoData-Update-0.2.3-x64.exe** under the same Windows account. This offline update reuses the installed runtime and preserves your preferences. You can update directly from 0.2.1.

For a new installation or an upgrade from 0.2.0 or earlier, run **SoLoData-Setup-0.2.3-x64.exe**. Before upgrading, back up your projects and close SoLoData. Use the same Windows account. Select CUDA in the full installer for GPU support. Projects, preferences and downloaded weights stay in place.

Use the small offline update for repairs and later compatible application releases. It checks the installed runtime and refuses a downgrade. If it requests the full installer, use the full package for the target version. See the [Windows build and update guide](packaging/windows/README.md).

## Visual help and optional AI chat (Windows)

The assistant checks suggested routes locally before displaying or reopening a conversation. It can omit conflicting steps and hide potentially harmful advice about data removal or relabeling. These checks have limits. Verify the cited instructions and keep a backup before changing data. Changing classifiers does not require changing manual labels. Check the split again after changing the model selection.

Open **F1 → Ask AI**. In [OpenAI API keys](https://platform.openai.com/api-keys), create a dedicated personal project key. Set **Monthly spend limit → Set hard limit → $20** before saving it in SoLoData. OpenAI enforcement can lag. The app never configures your account. It uses Windows Credential Manager on this computer only. Remove the key in the same dialog. No shared key, environment variable or configuration file is required.

In **F1 → Ask AI**, choose a built-in guide or the steps suggested in an answer. **Pictures** places numbered arrows on local views. Labeled examples from synthetic projects show controls in closed windows and unavailable panels. For fiber measurements continue through the axis check, calculation, result and confirmation. **Show in app** highlights the controls in place. Both can navigate or scroll. You choose when to press buttons. If a page change could start processing or interrupt an edit, follow the highlighted prerequisite yourself. The eight built-in guides and ordinary Help work offline without a key.

For a restricted key, enable **List models → Read** for Check access, **Responses → Write** for GPT-5.6 Terra and **Embeddings → Request** for hybrid search. **Send** incurs API charges. Hybrid search combines keyword ranking with semantic similarity. It sends the question and unindexed manual text to OpenAI Embeddings. The initial index for each language can take several requests. Only document vectors and cache identifiers persist locally. Disable hybrid search for keyword retrieval only. An unavailable embedding permission or local index can trigger a visible keyword fallback. The offline preview shows the text request before semantic ranking, so final excerpts may differ.

**Enter** sends the question and **Shift+Enter** adds a line. Use **Open separately** to read the conversation in its own window and **Dock** to bring it back. In the left sidebar, search by title or date, reopen a chat to continue it, or select it and confirm deletion. **New chat** starts a separate conversation. SoLoData keeps text exchanges, sources and steps locally, encrypted for your Windows account. Closing the assistant preserves saved chats.

Each request includes the question, app version, UI catalog, manual excerpts and up to three recent text exchanges from the current chat. **Attach window** previews the main window. Check the whole image for sample names, paths and private data. The PNG goes to OpenAI once with the question. That exchange stays only in the open conversation and is excluded from saved history and follow-up requests. Responses use `store=false`. Verify answers against the linked articles. The versioned [system instructions](src/desktop/ai_help/system_prompt.md) and [workflow notes](src/desktop/ai_help/knowledge) complement built-in Help and factory references.

The shared local estimate includes GPT-5.6 Terra text and image input, output and embeddings at standard rates. Per million tokens, [Terra](https://developers.openai.com/api/docs/models/gpt-5.6-terra) costs $2 for ordinary input and $12 for output. [Reported cache reads and writes](https://developers.openai.com/api/docs/guides/prompt-caching) replace ordinary input at $0.20 and $2.50 respectively. Embeddings cost $0.02 per million tokens. It stops before exceeding $18, leaving $2 for uncertainty. Pending or unconfirmed calls reserve their estimated maximum. Only UTC months and totals are stored in the usage database under Local AppData. This counter covers one Windows user on one PC across key changes. Check actual billing in [OpenAI Usage](https://platform.openai.com/usage). [Spending controls](https://developers.openai.com/api/docs/guides/spend-limits) apply across devices.

Run `python tools/check_openai_secrets.py` for the Git index, `--revision HEAD` for a commit or `--payload PATH` for a staged application directory before distribution.

This release adds SoLoImage layers, TIFF stack viewing and reusable recipes. It also adds a manual mask workspace, SAM prompts on the model grid and a trash folder for prepared datasets. Check the version in the window title or run `python app.py --version`.

Developer and agent guidance is in [AGENTS.md](AGENTS.md). It links to the architecture and scientific conventions, verification commands, and task publication rules.

Previously named FiBreath. Existing projects and panel layouts remain compatible. The repository keeps its existing name, Fibers-Segmentation.

[Earlier release notes, November 2026](docs/SOLODATA_RELEASE_2026-11-11_RU.md).

A local Windows application for microscopy image processing, tile review, feature extraction, manual object classification, model training and evaluation. [Additional guide](README_RU.md).

## Start

The Windows launcher opens a small progress window before dependency checks. Percentages indicate completed stages (libraries, interface, project, workspace), rather than estimated time remaining. The indicator closes when the application is ready or startup fails.

In **Objects → Masks → Automatic**, choose **Trace new object**, close the contour with Enter or a double-click, then **Create object from contour**. Refine the draft using Brush and Eraser, adjust brush width, and use Undo or Show original mask as needed. Choose **Save object and label** to publish the final mask and open the new object in Gallery. Cancel discards the unpublished draft. The enclosed region becomes a manual mask without intensity thresholding, with a new unclassified ID and all six features recalculated for labeling. A simple contour must form one 8-connected component within valid native pixels and must not touch existing masks. Current measurements are required; tiles with no detections are supported, up to 32 MP. Publication creates a new measurement version; Undo last mask change restores the parent. Full extraction starts fresh.

Double-click **launch_app.cmd**. The launcher checks the configured interpreter, the project environment and PATH. Qt uses PyQt6 or PySide6. Processing works offline. The app reopens the last successfully selected project. If that project cannot be opened, the default project opens with an explanation. An explicit project takes precedence. Use `app.py --project <project.json>` or `launch_app.ps1 -ProjectFile <project.json>`.

When the header says **No project selected**, choose **New project** or **Open** in the highlighted bar to enable image and prepared tile imports. This applies on first launch and after automatic fallback. To continue using the default project, open `data/projects/default/project.json` explicitly.

Alternatively, from the project directory:

```powershell
& ".venv\Scripts\python.exe" -B app.py
```

On another computer, install Python 3.11+ and create a local environment:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

This release includes source code and a Windows launcher. An independent bundled EXE is not included.

### Standalone pipeline and integrity checks

For OME-TIFF with linked planes, keep the referenced TIFFs beside the main file or in subfolders and use relative references. Project import copies only the selected file. For project import, stack viewing, cross-channel ROI measurement or an instance map, export a self-contained TIFF and verify the axes and scale. OME-XML with a DTD, custom entities or more than 16 MiB of UTF-8 metadata is rejected. See Help → Sources for the structural limits.

Choose a trusted local Python executable outside the data project for SAM. Official weight downloads check HTTPS destinations, redirects and the file digest. Keep existing weights when a download fails.

Run `python main.py --help` for all paths and modes. For one prepared dataset use `python main.py --mode extract_features --output-dir <tiles> --features-dir <results> --dataset <name>`. Repeat `--dataset` for several datasets. Omitting it selects all eligible datasets. In Python, `dataset_names=None` selects all and `dataset_names=[]` selects none. Read the JSON summary on stdout and the diagnostics on stderr. Exit codes are 0 for success, 1 for processing failure, 2 for invalid arguments and 130 for interruption. The first CSV is under the dataset directory. Later measurements use numbered subdirectories. Read `datasets[i].features.csv_path` from the summary.

For tile exclusion use `python main.py --mode manage_tiles --output-dir <tiles> --dataset <name> --exclude 4,12-18`. RAW copies move only if the manifests confirm a shared preparation. An unrelated default RAW folder is skipped. With an explicit `--raw-output-dir`, an incompatible pair stops the operation. A blank name or malformed range produces usage on stderr and exit 2. On Ctrl+C during processing, `cancelled` is true. If `incomplete` is true the counts are placeholders. Check the output folders for completed work.

- Export the complete OME-TIFF stack if a plane is missing. Recorded black frames are valid. Reduced previews use one area averaging grid across strips and channel layouts.
- Keep the original CSV, masks and project databases together. If a recorded digest changes, restore a verified copy or repeat measurement. Earlier versions without a digest cannot prove the original CSV contents. A new measurement does not inherit manual review automatically.
- Archives check recorded source hashes and the measurement history required for Undo. Check project files also inspects legacy labels. Corrections check masks on other tiles before carrying them forward. Keep older manual layers without a checksum for reference only.
- Confirm a changed selection when reimporting tiles. Repair incomplete annotations or missing masks before export. Preserve experiment groups across copies and class filters. Recreate an incomplete comparison report before activating a model.
- After changing an AI key or removing a conversation, select a chat again before sending a draft. A failed screenshot is removed. The default text retry stays out of history. Replies flagged for key or embedded image data are discarded before display and reuse.
- Rebuild older 16-bit overview maps to display the corrected colours. Source intensities remain unchanged.

## Workflow

1. Create or open a project. In **Data**, click **Add images** and check the sources to process.
2. In **Preparation**, select the image, channel, slice/frame, filters and tile size. Calibration defaults to supported TIFF metadata per source, with a manual option. Hover over **?**, click it or press **F1** for help. Preview the whole image before preparing the checked TIFF batch.
3. Select a prepared **Dataset**. In **Tiles**, inspect the overview, model/native crops, ownership masks, and polygons. Exclude or restore tiles by ID, then mark the review complete.
4. Open **Objects → Masks** to draw on the active tile in **Manual**. Choose **Automatic** to inspect measured masks or search for objects, or **SAM** for model proposals. For measured objects, use **Classes** for labels and **Features** to inspect one object. **Gallery** shows crops and a table for batch review.
5. In **Results**, inspect **Charts** and the **Feature table** or export CSV, Excel and ML data. Select a table row and click **Open object** to inspect it in **Objects → Features**. **Export visible rows** uses the filters on this table.
6. In **Models**, choose **Object classes**, **SAM masks**, **Instance segmentation** or **Pixel map** according to the output you need.
7. In **SoLoImage**, compare image layers, browse a TIFF stack or replay a recipe. **Ctrl+Shift+P** searches commands by name and synonym in English, Russian and Hebrew. Select a row and press Enter. The note below the list explains any missing input.

### Safe saving and recovery

- External datasets are read-only. To edit a tile, assign a class or exclude a tile, import a copy into this project. If the path still leads to another project, stop and check the copy before editing.
- Save exported images under a new name. A standalone viewer can save outside project folders.
- For a results table or ML bundle, choose a new file name, for example results_02.csv for a second CSV. Use your export folder or a folder outside all projects. If the name is already in use, keep the existing file and pick another name.
- If an import finishes but the list cannot be refreshed, reopen the project and verify the images before importing again. An outdated list cannot replace the saved one. A search index warning alone does not mean the import failed. Use Refresh catalog in Project database to update the index.
- When you switch projects or languages or close the editor, choose Save changes to keep the edit in its original project. Discard changes drops the unsaved edit. Cancel transition keeps the window and the edit open. If saving is uncertain, check the active version before trying again.
- For matching drafts of the same region and pixels, the version number determines the order. If 002 cannot be verified, 001 may open for viewing only. Choose Retry reading drafts to check again. Use Continue from this version… only if you intend to start a new draft from the displayed version. Verify the class and outline before export.

### Review tiles

In **Tiles**, select an individual tile on the overview map or in the list and click **Preview tile** to open its Native view. Double-click a list row to open Native directly.

If nothing is selected, click **Edit tile…**, then click a tile on the map. **Cancel selection** stops waiting for a click. You can also select a tile first and check its number on the edit button. Editing requires an ownership mask. Selecting a tile keeps the map position and zoom.

Drag the map with the left or middle button to move it in any direction, even at Fit. Use the middle button while the ruler or contour is active. The wheel zooms and **Fit** centers the full map again.

Use **Tiles → Review by working area** for a dataset prepared from a project TIFF. Draw an outline and save it for that channel, plane and mode. In **Working area**, Review tiles checks active tiles wholly outside the working area. Leave **Exclude boundary tiles** on to also check tiles with at least one owned pixel on the line or owned pixels on both sides. Switch it off to keep them. Toggle Tile boundaries to show blue outlines of all tiles, including unchecked and previously excluded tiles. This does not change the selection. Click any active tile on the map to check or uncheck it, including tiles inside the outline. Edit outline returns to drawing and clears the proposals. Each new review includes restored tiles. Each checked tile is highlighted in orange on the whole TIFF and labeled with its number from the list. Use the arrow keys to inspect the original crops. Uncheck any tile you want to keep, including tiles with measurable fibers. Its highlight and number disappear from the overview. In **Noisy area**, inspect and check proposals wholly inside the outline individually. **Exclude checked tiles** applies the selection. Select an excluded tile in **Tiles** and click **Restore** to return it to measurements. The overview rebuilds automatically. If interrupted, choose **Rebuild overview**.

Completely black tiles are excluded automatically during preparation/import and when **Tiles** first checks an existing private dataset. Only exact zeros in valid native pixels count as black: even a single value of 1 remains active, including 16-bit data. Padding and reduced model previews do not decide exclusion. The list explains automatic exclusions, and maps keep the tile ID with an orange **EXCLUDED** label. **Restore** manually includes a selected tile and remembers that choice for the same input version. **Check black tiles** repeats the check. Source images, masks, annotations and excluded model PNGs are retained. Measurements require recalculation after the active tile set changes; historical measurement files remain intact.

### Create masks and check object classes

**Objects → Masks** opens the active tile in the main window. Choose one of three modes.

- **Manual** opens first. Click **Draw contour**, place points along the boundary, press **Enter** and click **Use contour**. To paint with the brush, start with **New object**.
- **Automatic** shows existing measurements without starting a search. For classical segmentation, check the thresholds in **Search settings** and click **Find and measure objects**. Saved annotations limit the search to candidate regions. An empty annotation yields zero objects. Without an annotation the search detects contours automatically. **Find and measure again** processes all active tiles and starts a new measurement version. Corrections and manual classes stay with the previous version.
- **SAM** uses the selected model to propose masks. For one object, use **Interactive prompts**. For automatic proposals, choose **AMG** or **AIS** when available.

In **Manual** and **SAM**, full v3 tiles open on the padded model grid. Use **Region → Annotation grid → Native** to check fine details. Choose **Open in separate window** for more room. Choose **Return to workspace** to bring the same draft back to the main window. **Ctrl+S** saves the draft. To publish a reviewed tile object, assign a class, click **Confirm mask and class**, then choose **Dataset → Publish reviewed objects**.

- **Reuse measurements for training.** In **Automatic**, click **To dataset**. This opens **Manual → Dataset** on the same tile without copying any masks. Choose **Import measurement masks** to copy the masks into a draft for review.
- **Measured masks.** In **Automatic**, **Trace new object** adds a missed contour. Inspect the image in **Source scale**, **Model grid**, **Masks** or **Compare**. **By class** colors masks by their manual class and shows unclassified objects in gray. A yellow frame marks a selection. Pink hatching shows manual additions to measured masks.
- **Review and classification.** Select a mask and open **Classes**. Selecting several masks limits navigation to those objects until you click **All on tile**. Use a quick button or keys **1–6** to save a class. Clear **Open next after assigning** to stay on this object. **Next unclassified (U)** skips labeled objects. In **Gallery**, use **Open object's tile** for context, **Edit object mask…** for corrections and **Export training CSV / Excel** for reviewed targets.

In **Objects → Gallery**, **Classified only** and **Unclassified only** filter the gallery by saved manual class. Check **Queue for class prediction** to build a persistent selection of individual objects without assigning training targets. In **Objects → Classes → Class predictions…**, choose **Saved masks for model review**, or continue selecting whole tiles. Resize/maximize the window and drag the list/preview divider; separate tabs show the tile, exact mask and intensity crop. On small displays the controls scroll. Checkboxes choose the prediction set; selecting a row only previews it. The pool belongs to its dataset and measurement version; a new extraction or mask correction starts a new pool. Objects that receive a manual class or belong to excluded tiles are skipped.

**Results** also offers an Excel copy of the full measurement table, an ML ZIP with aligned predictor, target and metadata CSVs for manually typed objects, and feature statistics for the current dataset. The Charts tab includes histograms, scatter and box plots, sample covariance and Pearson correlation.

Excel exports use dark headers, alternating row shading, a frozen first row, column filters and bounded column widths based on a sample of up to 200 rows. Data rows remain compact. Long text is stored in full: select the cell to read the Excel formula bar or widen the column. Numeric formats preserve the stored values. This style works with any dataset and column names. Tables in the application use matching headers, alternating rows and clear selection in both light and dark themes. Hover over a cell to read its full value. CSV exports contain data without visual formatting.

In **Results → Charts**, drag inside the plot to pan and use the wheel to zoom. Drag the divider to change the chart height or collapse **Chart settings**. **Chart colors** controls the data, background and matrix palette. The separate chart window can be moved and resized.

**Dataset** selects an existing prepared tile dataset in the current project. It is empty until preparation finishes or existing tiles are opened. **Open tiles… / Open prepared tiles** opens one dataset folder previously created by this pipeline, containing model PNGs plus `native`, `valid_masks`, and `overview/*_tiles_coords.json` (v3). Select the individual folder, for example `data/2_sliced_tiles_1500/synthetic_sample_01`, rather than its parent. This skips TIFF filtering and slicing.

The checkboxes in Data select images for the next preparation. One image can have several prepared versions. The Status column links the source to its dataset numbers. The selector distinguishes versions by automatic boundary protection or preparation time. Hover for the full path. The tile picker starts in the selected folder when available, otherwise in the project folder. To browse the files directly, choose **••• → Open dataset folder**.

To remove the selected version, choose **••• → Delete dataset… → Move to trash**. Check the path and the number of saved annotation versions before confirming. The working list is renumbered. Files remain on disk until you choose permanent deletion.

Open **••• → Dataset trash…** or **Project → Dataset actions → Dataset trash…** and select a version. **Restore dataset** brings it back with its links. **Delete permanently…** shows the folders and file size before confirmation. It deletes those private tile folders including raw crops and tile edits. Source images, separate annotation files and measurements remain, but annotations that need the deleted tiles may no longer open. To finish interrupted deletion, retry it from the trash. New imports, preparations and measurements skip folder names still reserved by an active or trashed dataset, even if a folder is missing.

In Data, highlight one row and choose Delete image… to move it to image trash. Checkboxes only select the processing batch. Files, annotations and prepared datasets remain available. Use Restore image… to return the same image without importing it again.

**Data → Add images** accepts TIFF and single-frame PNG, JPEG (.jpg or .jpeg), BMP and WebP. For non-TIFF images, use plane 0 and set a known calibration manually. Print DPI is ignored. Coordinates follow the stored pixels without EXIF rotation. RGB channels are 0, 1 and 2. PNG retains 16-bit samples. Prefer lossless originals for measurements because JPEG compression can change intensities.

New project asks for a folder name and parent directory, then creates `<parent>/<name>/project.json`. Each project keeps its own `sources`, `previews`, `runs` (tiles, raw crops and animations), imported `datasets`, `annotations`, `measurements` (including object crops) and `jobs`. SoLoData copies exact source bytes in a cancellable background job; allow enough disk space for large files. The default project is empty at `data/projects/default/project.json`; startup does not import images. New preparation settings create another run. Opening prepared tiles copies that dataset into the project; exclusion/restoration changes only the private copy and keeps native crops and metadata.

Example paths for a synthetic dataset include `sources/synthetic_sample_01.tif`, `runs/Preparation_001/tiles/synthetic_sample_01`, `previews/synthetic_sample_01/Preview_001`, `annotations/synthetic_sample_01/Labels_001`, and `measurements/synthetic_sample_01/Measurement_001`. UUIDs are internal JSON identities. Legacy managed directories are renamed with an exact project backup and rollback journal in `backups/Storage_layout_001`; measurements and manual labels retain their identities and bytes. Required v3 `native`, `valid_masks` and `overview` folders are preserved. Temporary staging folders are removed after an operation.

**TIFF slice/frame** is the zero-based Z-depth, time T or image I index, separate from channel. Index 3 selects the fourth slice. A plain 2D or RGB TIFF has one plane, so 0 is read-only. No stack projection or merging is performed.

**From TIFF metadata** displays the selected source calibration read-only and resolves each processing source separately. It accepts positive, finite and equal X/Y sizes (relative tolerance 1e-6) from OME PhysicalSizeX/Y or ImageJ units plus reciprocal X/YResolution. OME's default physical unit is µm; 400 nm/px converts to 0.4 µm/px. Print DPI, objective magnification, unsupported units and unequal X/Y pixels are not used automatically. **Manual / source pixels** applies one entered value to the whole batch; 0 keeps pixel units. Each run/measurement records its resolved calibration and origin; older results and the immutable factory catalog are unchanged. See the [OME schema](https://www.openmicroscopy.org/Schemas/Documentation/Generated/OME-2015-01/ome_xsd.html) and [tifffile metadata documentation](https://www.cgohlke.com/docs/tifffile/).

### Check which TIFF a measurement belongs to

Each prepared version retains its channel, plane and calibration. For example, 100 pixels at 0.5 µm per pixel give 25 µm². Replacing the source does not rescale old tiles. To apply a different scale, save the mode and value together and prepare a new version. Importing another file leaves unsaved edits in the form. Automatic calibration keeps pixel units when metadata conflict, units are unknown or X and Y differ.

Processing uses the high byte of uint16 data. Values from 0 through 255 become zero and 256 becomes one. Weak signals can disappear during processing. The TIFF retains the original values.

SoLoData checks the source and prepared tiles with SHA-256 before reuse. Different files can share a path and a modification time. If the data changed, prepare another version or reimport the dataset. Preserve the complete set of files to review an earlier result. Verification requires additional disk reads for large datasets.

An empty TXT confirms there are no objects on that tile. Automatic detection may fill in tiles that had no annotation at import. If a previously imported file is missing, damaged or part of an unverifiable older set, restore the originals or import the TXT folder again. Check the coordinate rule before measuring again. A failed measurement leaves the previous version on disk.

When preparing files with `BiomedicalPipelineManager`, a numeric `pixel_size_um` sets a manual scale. If neither scale nor mode is set, the program checks each TIFF's metadata. To explicitly keep pixel units, pass `calibration={"mode": "manual", "pixel_size_um": None}` with no scale. A separate `extract_features` run uses the recorded v3 preparation settings. An older dataset without a preparation record cannot establish the origin of its scale.

## Project database and backups

Excluding, restoring and automatically excluding black tiles in the app keep the project write lock through the file moves and history update. If saving fails before the new `project.json` is published, the app restores the previous tile locations, RAW copies, exclusion reasons and measurement status. A completed save remains in effect even if the final notification is interrupted. Reopen the project and check the active tiles before retrying.

**Project → Save project to archive…** creates a ZIP of the whole project folder, including its TIFFs, tiles, annotations, measurements and manual labels. Pick a destination outside the project with space for the ZIP and a temporary unpacked copy. SoLoData checks each file's SHA-256 and the data needed to open the project before publishing the archive. Restore any missing project files or import external files before archiving.

On the second computer, click **Open**, select the SoLoData ZIP, and choose a parent folder on a local disk. SoLoData verifies the archive again, then opens the project in a new folder. For ZIPs made with another program, extract the project folder and open its `project.json`. Install Python and any external model weights separately.

**Help → Project database…** checks the local SQLite metadata catalog and browses saved datasets/history in pages of 100 rows. Sources and datasets are numbered from 1 in project list order. The dataset selector and database show the number with the name, so two preparations named `Sample` can be distinguished as `1. Sample` and `2. Sample`. The database also shows the source TIFF for each dataset and the dataset associated with each history event. An em dash indicates an unavailable association. **Refresh catalog** creates or updates it; **Rebuild catalog** preserves an old damaged catalog under `backups/Database_catalog_001` before replacing the index. Maintenance is disabled during processing.

Opening this window and refreshing/rebuilding the catalog performs a full integrity check. Page and dataset/history navigation checks the JSON fingerprint and record counts without repeating the full scan. Reopen the window or choose **Refresh catalog** to repeat the full check. Failed database initialization closes its connection immediately, including for damaged SQLite files; it does not repair the file or replace authoritative manual labels.

`project.json` remains authoritative. Saving a project also updates its derived `project.sqlite3` catalog in a transaction; a catalog failure does not cancel the JSON save. Read-only opening of an older project creates no database. SQL queries verify the JSON SHA-256 and refuse stale catalog data. TIFFs, tiles, scientific CSVs, masks, manual labels and models remain in their existing files. Catalog freshness does not establish measurement freshness or image availability.

**Back up project metadata…** creates matching JSON/SQLite snapshots with a `METADATA_ONLY.txt` notice. For a complete backup, stop processing, close SoLoData and copy the **entire project folder** to another disk. Opening its `project.json` resolves owned active paths under the new folder. Opening does not modify files; the next normal save preserves the original JSON in `backups/Project_relocation_001` and records relocation. Scientific files, manual labels and historical signatures remain unchanged. Annotation drafts verify pixels, validity and context. External images, weights and Python environments must be copied or installed separately. Work on a local disk; a shared SQLite file on a network drive or cloud synchronization of a live database is not supported.

### The project opens after a transfer but its tiles are unavailable

1. Open **Help → Project database… → Check project files**. This quick check identifies missing files and folders referenced by the project, independently of the SQLite catalog. On **Tiles**, read the path shown for the selected dataset. For example, `runs/Preparation_001/tiles/<image>/overview` is under the folder containing `project.json` and must contain exactly one `*_tiles_coords.json` file.
2. If the folder or file is missing, locate the same preparation run on the original computer or in a full backup. If several manifests match, compare with that run. A different run can use the same image name with different tile boundaries. Preserve the partial copy and its measurements. With SoLoData closed, copy the whole original project to a **new folder**, including its `sources`, `runs` or imported `datasets`, `annotations` and `measurements` folders.
3. Open the `project.json` at the top of the new copy and view a native tile. For a measured dataset, check that the expected measurement and saved manual labels reopen. If only a source TIFF is available, use it to prepare a new dataset and keep the historical measurements separately.

Developer diagnostics: `python tools/project_database.py --project <project.json> status`; `sync`, `rebuild`, `list datasets --status ready`, `list history --action assign_object_class`, and `backup <new-directory>` are also available. Maintenance commands use the desktop project lock. [Database research and implementation report](docs/DATABASE_RESEARCH_2026-11-11_RU.md).

## Help and safe settings

**Help** opens a searchable application guide and the pipeline parameter reference. **F1** opens help for the focused parameter or current page. Use the clickable **?** badges or a field’s **Explain this parameter** context action for the same article.

The start page walks through a first run with one TIFF. Each workflow chapter starts with practical instructions and links to related guides and parameters. Search accepts several words, for example `empty TXT` or `Excel ML`.

The reference shows a comparison table above the detailed guide. Select a row to read the article below, or browse the linked index grouped by processing stage. Each article shows where to find the setting and gives a practical check alongside units, validation rules and related controls. Factory defaults come from the immutable version 4 catalog. Help displays a snapshot of the form, including unsaved edits.

Use **Help → Restore saved settings** to return the form to the last successfully saved project settings. **Restore factory defaults** restores the full baseline for future processing; a field's right-click **Use factory default** restores just that parameter. These controls update settings rather than completed runs or annotations.

**Settings…** in the top bar collects all processing options and the starting values for both editors. **Save processing settings as my default** stores the default for new projects. **Load my default** loads it into the current project draft. To change what factory reset restores on this computer, check **Save processing settings as factory settings on this computer** and click **OK**. The set remains available after a restart. The reset is disabled when the current processing settings already match it. To recover the shipped reset target, load **Settings shipped with SoLoData** and save those values as factory settings. The editor tabs apply their values when an editor opens.

Invalid edits are highlighted in red and explained with the allowed range and factory value. They cannot be saved or used to start processing; closing the window keeps the valid saved settings. If an older project already contains invalid settings, startup first backs up its exact original bytes in a unique `.recovery` subfolder, then repairs only the invalid fields. Valid choices and project data are preserved, and changes are recorded in history; unsupported settings are retained in the backup and recorded when removed.

## Filters and workspace

The bottom bar shows the current or last operation. Progress and **Stop** appear while a job runs. Open **Log** for details. The application remembers the selected theme and whether the log is open.

The **Ruler** measures a straight segment or a polyline. In polyline mode, click to add vertices and double-click or press **Enter** to finish. Right-click a segment to change its color. The ruler and contour menus set color and line width (1–12 screen pixels). Shift aligns a segment and Esc clears the measurement. Length is shown in source pixels when the transform is known and in micrometres when calibrated. Use Native for precise endpoints.

In **Preparation → Choose filters**, enable or disable each step and edit its parameters:

| Step | Setting | Default parameters |
|---|---|---|
| Bilateral denoising | `enable_bilateral` | Diameter 9; intensity sigma 45; spatial sigma 15 |
| White top-hat | `enable_tophat` | Radius 85; 171 × 171 elliptical kernel, followed by min–max normalization |
| Gamma correction | `enable_gamma` | Gamma 1.2; exponent `1/gamma` |
| Morphological closing | `enable_closing` | 17 × 17 elliptical kernel; protective mask only |
| Protective dilation | `enable_dilation` | 5 × 5 elliptical kernel; protective mask only |

All five steps are enabled by default, including when opening an older project without these switches. Turning a step off retains its parameter values. Closing and dilation affect the protective routing mask, rather than the filtered grayscale image or a physical diameter mask. Protective Otsu thresholding still runs on the current grayscale when filters are disabled. Existing prepared tiles retain their saved processing settings; changing these controls applies to preview and new preparation jobs.

**Preparation → Protective mask → Automatic tube protection** is off by default. It starts at 0.25 of Otsu and uses the highest local threshold down to 0.20 that connects protected parts in different preliminary tiles. Both limits round down with a minimum of 10. Eligible parts have at least 100 source pixels each. Their group must fit a tile and have a rotated bounding rectangle at least three times as long as wide. Turning the mode off restores the manual factor.

Recalculate the preview and check the protective mask and new tile map. Neighbors may be grouped and faint structures may still split. This option neither paints signal nor merges measurement masks. Preview takes extra time and temporary disk space. The coordinates manifest records thresholds and regions in `checks.auto_protection`. Existing runs are preserved.

Drag panel headers to rearrange the workspace. Double-click a docked header to detach its panel; double-click a floating title to maximize or restore. Use the return button to dock it again. The system window close button and the panel close button both hide the panel; reopen it from **Panels**. **Reset panel layout** restores the default arrangement. Layouts are saved between sessions.

Image panels, separate windows and full screen use the same icon toolbar. Buttons grow as the view widens and wrap in narrow panes. Drag to pan and use the wheel or zoom icons to change magnification. Use the enlarge icon or double-click to open an image window and **F11** for full screen. In **Contour**, the next edge follows the pointer. Click or drag vertices to measure a path, rectangle, ellipse or a copy of an outline. A simple closed shape reports perimeter, area and the diameter of a circle with that area. Object crops use the calibration saved with their measurement version.

Select **Compare side by side** in **Preparation** or **Compare** in **Objects → Masks → Automatic**, then choose **Open comparison window**. In Preparation, **Left image** and **Right image** let you pick any pair of Source channel, Filtering and Protective mask. Drag either image even at fit-to-window zoom. The two-image icon in other viewers opens **Compare with file…**. Equal-sized images can be overlaid, with the second image at 0–100% opacity. The views align at the pixel origin. Use matching acquisition coordinates and orientation when comparing channels.

The slider icon opens **Brightness and contrast**, with direct black/white levels and reset. These are display adjustments. The save icon exports a separate TIFF, PNG or JPEG. **Save displayed image** includes the current display and visible overlays at the decoded resolution. **Export saved file** uses the full saved file, copies its bytes in the same format, and uses the first frame on format conversion. TIFF and PNG can preserve 16-bit grayscale values from saved files. JPEG is lossy and 8-bit.

Numeric fields have visible **+** and **−** buttons using their established steps and limits; morphology kernels still step by 2. The wheel never changes numeric parameters, dropdown selections, sliders or dials, even when focused; it scrolls the surrounding form. Scrolling inside an open dropdown still works; the image wheel continues to zoom. **Fit to window** hides scrollbars; zoom shows them only where the image exceeds the viewport. Dragging then pans the image without artificial blank margins.

Resize panels using the separators between them. In Tiles, drag the horizontal divider above tile details/actions down to give the image more height, or up to show more controls. Its position is saved. Return a detached panel by dragging its title into the workspace and releasing at the highlighted location; it can dock beside another panel or in tabs. The title buttons detach/return, maximize/restore a floating window, and close. Detached panels keep the loaded images, mask selection and drawn contours, and the main window remains usable. Separate original-image windows support maximize/restore. **Reset panel layout** remains available as a recovery action.

**1:1** opens the saved image at original resolution in a separate window, with an Actual pixels mode. The Preparation tabs open a native-pixel region viewer. In Tiles, Overview requests a detailed boundary map. Direct original-file windows above 32 MP use the Windows image viewer to limit application memory.

In **Objects → Gallery**, select an object and choose **Open object's tile**. Its exact measured mask, ID and frame are highlighted in gold. **Highlight object** toggles the overlay. Native pixels are preferred; a labelled model fallback uses the matching coordinate scale. New measurements save exact masks and coordinates in `verification_masks/object_locations.json`, separately from predictors. Old grayscale crops require a unique exact foreground-intensity match; ambiguous matches request recalculation. The overlay does not change pixels or features.

**Edit object mask…** is beside **Open object's tile** and inside that tile window. Use **Brush (B)**, **Eraser (E)**, **Ctrl+Z** and **Show original mask**, then **Save mask edits**. Saving creates a new Measurement version with the same object ID and recalculates its six predictors. Other objects, IDs and manual labels are retained. The changed object's class is cleared for review, and Gallery returns with that object selected so you can assign its type and continue. The previous gallery position, tab and matching gallery/table filters are kept; only a condition hiding the edited object is relaxed, with a status message. Cancel or an unchanged mask creates no version. Native intensities, validity masks and YOLO stay unchanged. Current exact masks and a supported native tile up to 32 MP are required; the mask must remain nonempty, 8-connected, within valid pixels and separate from other objects.

The application has a SoLoData window/taskbar icon. If Windows keeps an old pinned icon after an update, unpin it, open SoLoData from Start and pin it again. For a source checkout, create the launcher shortcut with `powershell -NoProfile -ExecutionPolicy Bypass -File tools/create_shortcut.ps1`; the generated `SoLoData.lnk` sits beside `launch_app.cmd`. Recreate the shortcut after moving the application directory. The editable icon is `src/desktop/assets/solodata.svg`; `tools/build_icon.py` rebuilds PNG/ICO assets.

## Straight-corridor search and tile editing

**Drawing cursor** in both the tile and mask editors offers Crosshair, Dot, Arrow and Precision target. The same illustrated choices are in the arrow menus beside **Ruler** and **Contour**, separately for each tool and shared with its enlarged view. The pointer changes independently of brush or eraser size. In the tile editor, **Compare with original…** opens the original alongside a snapshot of applied edits, including unsaved edits.

**Contour** is a manual measurement overlay for path length, perimeter and enclosed area. Simple closed contours have a translucent fill; toggle **Fill enclosed area** in the menu. **Save contour…** exports editable image-pixel coordinates, appearance, calibration and measurements to JSON; **Load contour…** restores them on the same unchanged image, including another preview size. Displayed measurements use the current calibration. Use **Save displayed image…** for an illustration with the visible overlay. Contour drawing does not create a segmented object or change saved object masks; those are edited in **Objects → Masks → Automatic** or with **Objects → Gallery → Edit object mask…**.

In **Preparation → Straight corridor search**, set **Initial search window end** to the exclusive right/bottom edge in source pixels. For a 1500 px tile, **Automatic** gives `[1125, 1462)`. Enter 1400 for `[1125, 1400)` and up to 100 px of right/down travel. The start is 75% of the model side rounded down. At 1500 px, the manual end accepts 1126–1500 px and the left/up shift limit is 750 px.

The two sliders or pixel fields set how far to move that first window. At 1500 px, each full trial step is 22 px. A manual limit of 30 px adds trials at 22 and 30 px if needed. Factory shift settings are **Automatic** left/up and 0 right/down. If the straight search fails, Dijkstra uses the configured first window. The settings apply to new preparation runs.

To change tile intensities or background, use **Tiles → Edit tile…**, or open **Model** or **Native** with **1:1**, then choose **Edit tile**. Saving changed tile pixels makes earlier measurements stale; their files and labels remain on disk. The object tile window offers **Edit object mask…** for corrections made during labeling.

**Brush (B) → Pick intensity** samples the current native value from a valid pixel. Drag to paint that intensity or enter it manually. The brush radius is 0–150 source pixels (factory 3). Radius 0 makes a one-pixel line. The pipette preserves 8/16-bit values, and painting stays inside the valid region. Ctrl+Z restores a stroke. Saved edits record manually synthesized signal, including its sample, intensity and path. Later versions retain that flag. Recalculate and review the changed measurement mask before assigning classes or training.

- **Cut by line** extends a straight line to the tile edges. Click the side to remove or choose **Smaller side** by valid pixel count. Check the highlighted side and click **Apply** to fill it with zero padding. The straight and freehand erasers remove only the stroke footprint.
- **Local background** uses white top-hat inside a rectangle. In **Brightness (gamma)**, choose **Draw rectangle** to select any region directly, **Last background region** to reuse the filter rectangle, or **Whole tile**. Preview the correction and click **Apply**. Gamma 1.00 is neutral and higher values brighten dark and midrange tones. The eraser starts at radius 60 px from the immutable editor defaults catalog.

Use **Undo** and **Show original** before saving. **Save tile** publishes an active edited version with matching native/model images, validity and an edit record. Tile images shows that version. Recalculate measurements after editing, review the new object identities and assign types before exporting or training. Random Forest uses the numerical features of those reviewed objects. Saved older measurements and model reports retain their recorded input versions.

**Use saved edit…** activates a previously exported `edit.json` after source/scale checks. A native export or a model export at one source pixel per model pixel is supported. Redo edits from older reduced-model exports on native pixels. **Restore prepared tile** selects the prepared image again. Rebuild a cached overview when its warning says it predates active edits. The 1:1 editing window opens native source pixels even when launched from Model.

### Local Otsu at tile boundaries

**Objects → Masks → Automatic → Search settings → Import YOLO…** compares candidate regions on valid source pixels before thresholding. Match the exact case of tile names, use lowercase `.txt` and use one convention per folder. Choose **Pixel edges** for boundaries. A cell counts when its centre falls inside, with shared sides assigned once. This is also the rule for new manual outlines. Choose **Pixel indices** only for digital mask contours with known zero-based indices divided by model width and height, preserving at least six decimal places. At 1:1, coordinates 16 through 32 along both axes cover 256 pixels as boundaries and 289 as inclusive indices. Check the exporter if uncertain. A preview cannot identify the convention.

Use this import if you have existing YOLO polygon files. It loads candidate regions for measurement. You can close **Search settings** after importing. The draft controls remain in **Automatic** until you discard the import or the measurement succeeds. **Measure from TXT** skips active tiles without a matching file. **Find and measure objects** uses automatic detection on those tiles. Empty files request no objects. **Discard import** keeps the previous results and files. If polygons cross themselves, repeat or produce identical measured pixels at the same location, correct the indicated TXT rows and import again. A new measurement requires a fresh class review. Old sets without a profile retain historical filling. Their files are unchanged.

New imports save `polygon_profile.json` with the rule, grid transforms and TXT hashes. A pipeline call using an unversioned folder of non-empty TXT files must supply `polygon_profile='pixel_edges'` or `polygon_profile='pixel_indices'` to `run`. The measurement records the rule and input signature. For a 128 → 64 tile the linear scale is 2. Area already counts source pixels, including after manual changes. Apply physical calibration only once.

Automatic search uses only pixels belonging to the active tile before finding contours. For each detected contour or YOLO polygon, local Otsu uses its intersection with the tile’s validity mask at original resolution, even for a reduced model image. This includes genuine zero values. Pixels outside the active area and pixels excluded by a saved edit have no influence. An empty intersection yields no object. Accepted manual masks bypass Otsu.

The cleanup threshold sets a brightness floor on the 8-bit processing image. For local Otsu T > 10, the final cutoff is `max(floor, int(T × factor))`. Otherwise the floor applies. Pixels strictly above it enter the measurement mask. At fixed T=80, floor 25 and factor 0.70 give 56, while factor 0.45 gives 36. A weak middle at brightness 40 and background at 38 both survive the lower cutoff. Inspect the same native region and verification masks after changing these controls or applying local gamma.

New automatic and YOLO measurements record the method version in `measurement_run.json`. Earlier calculations could include pixels outside the tile. If **Results** warns that the method is unverified, the table is available for view only. Opening it leaves the old files unchanged. Choose **Objects → Masks → Automatic → Find and measure again** to create a new version. Check the new masks and classes because areas and object IDs may change.

## Manual classes and training export

When mask edits or published annotations produce a new measurement, its signature includes a SHA-256 checksum of the initial object-to-class assignments, even if empty. SoLoData checks these assignments by tracing the SQLite label history backwards. Older versions are checked against the evidence available at the time. If the labels and history disagree, stop editing and restore the entire project from one consistent backup. Keep the measurement files, database, marker and history together.

**Objects → Masks → Automatic → Merge without a bridge** takes the pixelwise union of two or more exact masks from one active tile. It recalculates all six predictors and calibrated area in a new immutable Measurement version. Gaps retain their existing pixels; tile intensities and YOLO files stay intact. Overlaps count once. Disconnected pieces can be one reviewed object, so topology and shape features reflect the remaining gaps. Unchanged object types carry forward; the new merged object starts unclassified. **Undo last mask change** reactivates the complete parent measurement and its labels while retaining the merged version on disk. Old results without exact binary locations and stale results require recalculation. A full measurement run creates fresh segmentation without these merge decisions.

The **Gallery** displays real verification crops saved during feature extraction. Select a card to inspect the larger image and choose its type with one of the six class buttons or keys **1–6**. Both save the class and advance by default. **←/→** move between visible objects, and **U** finds the next unclassified object. Gallery filters select a tile, search objects/classes, or show only unclassified objects; the feature table has separate search and class filters.

Under **More class controls**, the class selector and **Save class / Save and next** remain available. Choosing **Unclassified** and saving removes a previous target. Keyboard shortcuts **1–6** correspond to the class IDs **0–5** below; stored IDs remain zero-based.

| Stable ID | CSV target key | Class |
|---|---|---|
| 0 | particle | Particle |
| 1 | fiber | Fiber |
| 2 | self_crossed_tube | Self-crossed tube |
| 3 | crossed_tubes | Crossed tubes |
| 4 | agglomeration | Agglomeration |
| 5 | adhered_objects | Adhered objects |

Manual targets are saved in `manual_object_labels.sqlite3` beside the selected measurement version. Each assignment updates one target and its audit event in one transaction, without rewriting the feature CSV or project JSON. Old `manual_object_labels.json` files are validated and imported on first save; their original bytes are preserved. Targets remain bound to the dataset, measurement, tile, object and CSV digest. A new extraction starts without previous targets; mask corrections retain targets only for unchanged objects, and undo restores the parent version.

**More class controls → Export label snapshot (JSON)…** writes the latest targets for compatible older readers on a separate project copy. Keep the target database, `manual_object_labels_storage.json` and original JSON in full project backups. A missing/damaged target database must be restored from backup; the old JSON is not silently reused. The separate `project.sqlite3` catalog remains rebuildable metadata.

**Export training CSV** exports assigned objects by default, with numeric scientific features, `Manual_Class_ID`, `Manual_Class`, `Reviewed`, and source/measurement references. CSV target keys and IDs remain stable.

The numerical predictors are `Area`, `Aspect_Ratio`, `Solidity`, `Euler_Number`, `Endpoints`, and `Branch_Points`. `Area_um2` is included when calibrated. `Manual_Class_ID` is the training target. Original YOLO `Class_ID`/`Class_Name`, source identifiers, and measurement references remain in the CSV as metadata and are excluded from the predictor list.

## Models

Retain `Source_ID`, `Source_SHA256` and `Experiment_Group` when exchanging training tables. Older tables remain readable. If `Measurement_Space` is present it must be `source_pixels`. A warning about unverified provenance means you still need to establish independence. Copies and saved experiment groups also apply to classifier evaluation. If experiment assignments change, recheck the split before reusing a segmentation run. Resolve ambiguous contours and confirm shape and class again before using them as reference instances. If a saved crop, mask or model fails verification, restore the corresponding measurement or run.

| Tab | Input and workflow | Result |
| --- | --- | --- |
| **Object classes** | Train a decision tree, a random forest or both on reviewed measurements. | A class for each measured object. Compare classifiers on the same test objects. |
| **SAM masks** | Open **SAM data and fine-tuning…** to fine-tune the SAM1 ViT-B mask decoder on reviewed shapes. | Compare masks with the original model before activating a checkpoint for prompted segmentation. |
| **Instance segmentation** | Open reports from the separate SoLoData segmentation benchmark for YOLO11s-seg, Mask R-CNN or Mask2Former. | Review instance mask scores. Train these networks in the benchmark environment. |
| **Pixel map** | Train a separate random forest on reviewed masks or apply a saved pixel model to the selected tile. | A class map and overlay with no independent test score. Touching objects can merge. |

To compare instance segmentation, click **Add report…** and choose either `metrics.json` or `result.json`. Keep both files from one `SoLoData-Segmentation-Benchmarks` run together. Use matching `evaluate` reports for the same dataset, split, image order, reference count, model grid and protocol. A `smoke` run checks the workflow on example data. Choose **Clear comparison** to switch conditions. This tab reads reports only. It never loads network weights.

### Train and compare object classifiers

**Models → Object classes** uses reviewed objects from project datasets or a reviewed `.xlsx` or `.csv` training table. Choose the object classes and keep at least one classifier selected. Both are selected by default. The tree count applies only to the forest. Preview the 80/20 split and check class counts. Preview again after changing the model selection.

Whole TIFFs or experiments stay together in the default evaluation. Stratified objects provides a same-source check, including on a single TIFF. Optional K-fold tuning compares Gini and entropy within the training partition. Data charts show class counts, predictor distributions, Pearson correlation and impurity curves. With a holdout, the app adds a baseline that always predicts the most frequent training class. Compare the selected models against it using macro-F1, class recall and the confusion matrix. Only the forest has a permutation importance chart. Demonstration runs omit the baseline. Completed reports retain the data snapshot and predictions in `model_evaluations`. **Save selected model** exports a fitted object classifier as a `.joblib` file.

When a test split is unavailable, the split plan and chart show the reason and next steps. A one-group demonstration shows only training counts, and its action is **Train demonstration (no test)**. Add reviewed independent TIFFs/experiments and confirm their groups for an independent test. Save a chart with its toolbar’s disk icon: titles, descriptive axes/units, full class names, compared-series legends and missing-test warnings are included in the saved figure. Hebrew chart windows explain their English plot labels; their controls and Help remain Hebrew. **? / F1** opens the current chart’s guide.

**Split gallery** shows the saved objects in training, the held-out test and each validation fold. Open **Objects → Classes → Class predictions…** to run a saved tree or forest on unclassified measured objects from selected tiles. If the selected model is unavailable or the baseline is selected, choose a saved classifier before starting predictions. The project keeps the prediction snapshot and review decisions under `object_predictions`, separate from manual training labels.

The class catalog is shared with YOLO. IDs 0–4 retain the original numbering: `Sphere` means particle and `Curve` means fiber. Adhered objects is the additional class 5. `Class_Catalog_Version=2` records this mapping. Earlier manual labels are interpreted using their saved class key and migrated to these IDs on the next save; read-only viewing and export preserve the old label file.

## SoLoImage

Channel and plane indices start at zero. Local choices leave the Preparation parameters and checked batch intact.

SoLoImage sizes the command and workspace columns automatically. Scroll with the wheel or vertical scroll bar. The arrow keys ↑/↓ and Page Up/Page Down also work from the search field. Press Enter to open the selected command.

### Layers and particles

1. Open **Source layers** or **Preparation → Layers…**. On a whole plane the former compares with factory preparation, the latter uses the current settings. For the active tile, choose **Objects → Masks → Automatic → Layers…**. Tile layers use the Objects selection independently of the source selector.
2. Above 8 million pixels, drag a rectangle on the overview or click to move its center. Use the wheel to zoom, Ctrl + drag to pan and the coordinate fields to fine-tune the selection. Click **Open area** to load native pixels. In the layer editor, Shift-drag a rectangle. Choose background correction, a filter and a threshold. A manual threshold uses an inclusive interval in signal units. Dark polarity selects its complement. Otsu, Li, Triangle and Yen are available. Use a manual range on constant images. You can also import a binary TIFF, including a 1-bit mask, after checking the grid and position.
3. Click **Calculate** and inspect the background, filter and overlay. Choose **Pin as A**, adjust B, select AND, OR, XOR or A − B and recalculate. Changing the ROI releases A. All operations use copies. Particles use 8 neighbors, hole filling uses 4-connected background. A tile seam alone never excludes a particle. Coverage includes all valid pixels within the ROI, even zeros.
4. **Export layers…** creates `Classic_###` with TIFF drafts, a uint32 instance map, `particles.csv` and `manifest.json`. Excluded candidates have `instance_id=0`. Source pixels, protective masks, annotations and measurements remain intact. The working field including margins is limited to 8 million pixels. Choose a crop on larger sources and reduce the region or radius if the filter exceeds the computation limit.

**Marker splitting** is available in the manual mask editor and 2D Microscopy. Select a connected mask, use **More tools → Split by markers** and click inside the two intended parts. Another click moves the nearest marker. Inspect both colors and the sum of areas. Esc cancels the preview. Confirm split creates two disjoint drafts covering every parent pixel. Review both shapes and classes again. Two markers can also split an isolated fiber.

### Recipes

After calculating a source preview, choose **Record recipe…** or open **SoLoImage → Recipes…**. Select the channel, plane and optionally a rectangle with exclusive X1 and Y1. Background subtraction, filtering and morphology are optional. JSON records the parameters in processing order. Recipes exclude external binary masks, two-layer calculations and executable macros.

**Check files** validates the sources before export. Select the rows to process, then choose **Run checked…**. Object review is on by default. The limit is 10,000 retained candidates per file. Each `Recipe_###` folder holds `measurements.csv` with original signal statistics, a local `instances.tif` and `manifest.json` with ROI origin and per-source calibration. To resume, recheck and use the same export folder. Intact results are reused only for matching inputs, recipe and runtime. Use another folder to review approvals again.

### TIFF stacks

Choose **TIFF stacks** for a project TIFF or **Open TIFF from disk** to view an external stack without importing it. Check the series, axes and metadata. Set zero-based C, Z and T. Select maximum, mean, sum or median across Z, an XZ/YZ section or a point or rectangle profile across Z/T. Both range endpoints are included. Preview contrast is independent of stored values.

Use a self-contained TIFF with explicit axes and one XY plane per page. Estimated working arrays are limited to 512 MiB. Median holds the selected planes in memory. **Export result…** creates `Stack_###` with a manifest and TIFF or profile CSV and `.roi`. Projections describe 2D signal. Check slice and channel alignment independently.

## Curved fiber measurements

1. Select a single measured object under **Objects → Masks → Automatic**, then open **Features → Fiber…**. In **Regions…** you can also select an exact current object mask plus an optional line or polyline in the same channel. Verify the plane, channel and scale. Features prefers the recorded measurement scale, Regions its own calibration. Both can fall back to valid TIFF X/Y spacing or use pixels alone.
2. Inspect the axis on the original TIFF crop. For a single elongated chain the skeleton supplies an initial axis. An explicit region line or a verified split trace bound to that mask takes precedence. Move, insert or delete vertices, or draw an open, simple path inside the mask. The graph groups adjacent junction pixels and records individual branches and cycles. Loops, disconnected masks and junctions have no automatic path. Choose **Save graph** or trace a path manually. Network length is never assigned to one fiber.
3. Click **Calculate** to preview projected 2D arc length, endpoint chord and their ratio. Sections are equally spaced in pixel arc length including both ends. Normals use physical coordinates when calibrated. Cell-boundary widths and twice the distance to background pixel centers (2 × EDT) are separate estimates. A fully drawn mask provides its own boundaries. Multiple mask intervals, clipped boundaries, local repairs and strip limits can exclude sections from the median and IQR. Click the straightened strip to locate a sample on the image. Samples outside the crop are NaN.
   **Features** shows the median of accepted normal widths, mean width A/L and **Fiber AR** L²/A. A is the full mask area including repairs and L is the projected axis length. Check that the mask and axis cover one whole fiber. Even with no valid sections, A/L and AR remain available. AR uses calibrated dimensions when available. The ellipse axis ratio remains a separate predictor. Recalculate and save a new version to update an older report.
4. **Comparison** reports the measured length or median width minus an independent manual reference. Zero omits that reference. **Orientation** compares length-weighted tangents to isophotes weighted by squared gradient magnitude over the entire crop including background. Enable **Whole plane** before calculating to include that distribution too. Angles are counterclockwise from X with Y up, in 5° bins over [0°, 180°). The pixel-grid gradient approach follows the local gradient method in [Fiji Directionality](https://github.com/fiji/Directionality/blob/738176dae4e592ee6f6d54585dc4cd00fdd4eef8/src/main/java/fiji/analyze/directionality/Directionality_.java#L1334-L1427). The Java calculation loops from local_gradient_orientation, prepareBins and [ImageJ convolveFloat](https://github.com/imagej/ImageJ/blob/a376e43fad41a7337f7f01433c9673ed376b40e6/ij/plugin/filter/Convolver.java#L231-L295) were run in isolation with a simple pixel array adapter. For a 5° step the reference uses 37 positions including both 0° and 180°, folding the last into the first. Maximum absolute bin fraction error was below 1.1 × 10⁻⁸ on 37 synthetic images. Tests include a saved uint16 ramp reference. The full plugin was not run.
5. Review the path, then choose **Confirm and save…**. The `measurements/Fibers/Fiber_###` folder contains `manifest.json` with settings and checksums and `branches.csv`. A confirmed axis also adds `summary.csv`, `axis.csv`, `sections.csv`, `orientation.csv` and `strip.tif` (float32). CSV source_x, source_y use zero-based TIFF pixel centers with Y down. Reopen a version with the same mask, acquisition and scale. Export copies a saved version to a new folder. The original masks, manual labels and six classifier features stay unchanged.

Default step and radius are 2 and 32 px. Limits are 4 million crop pixels, 50,000 skeleton pixels, 10,000 vertices, 25,000 sections and 4 million strip samples. Use a larger step or smaller radius for oversized strips. Synthetic strips and arcs do not establish accuracy on experimental images. Inspect endpoints, thin diagonal structures and crossings carefully. A single projection cannot determine true 3D length.

## Regions of interest and intensity profiles

Open **Preparation → View whole image… → Regions…** on a registered source. Alternatively, select objects on one tile in **Objects → Masks → Automatic**, then open **Features → Regions…** to transfer verified mask snapshots, including holes, to the native grid. For older runs without a saved SHA-256, checks use available source attributes including size and modification time. New sets bind to the current SHA-256.

1. Draw a point, line, polyline, rectangle, oval or polygon. Enter finishes a path and Backspace undoes a vertex. Set names, groups and colors in **Edit region…**. Checkboxes control visibility. Select **rows** for measurement. Union and intersection create separate exact masks.
2. Choose measurement channels independently of the preview. SoLoData uses zero-based indices. Three regions over two channels yield six rows. Verify registration before confirming incomplete OME positions. Conflicting positions prevent measurement. Register misaligned images separately first.
3. Select a straight reference line and click **Set scale…**. For example, 10 µm across 20 px gives 0.5 µm/px on both axes. Compare with TIFF metadata. **TIFF** restores available X/Y sizes. Local calibration leaves the project scale and previous measurements untouched.
4. Click **Measure** and select a line row to explore the intensity profile. Samples include both ends at arc length intervals up to one pixel. Select an odd strip width of 1–101 px and bilinear or nearest sampling. Outside samples are omitted and `count` reports the number used. Measure again after changing the selection or settings.
5. **Export CSV…** creates a new folder with `measurements.csv`, optional `profiles.csv` and `manifest.json`. **Save set** publishes a new version under `measurements/Regions` with a project-relative link. **Open version…** restores geometry, masks, local scale and settings on the same source and plane.

**ImageJ exchange.** Use **Import…** and **ImageJ…** for points, straight lines, rectangles and simple integer polygons in `.roi` or ZIP. Confirm the association and check the overlay. Names, coordinates, C/Z/T or a linear stack index are preserved. Zero means unbound in ImageJ. Skipped shapes are reported. Keep ovals, polylines, exact masks and styling in a project set. Legacy contour JSON requires a matching image. Limits per measurement are 10,000 rows and 250,000 profile locations.

For a point or area, select a result row and open **Intensity histogram…**. The plot groups values into up to 256 bins. CSV keeps exact frequencies of all observed levels, including zero. On a line profile, use the mouse or arrow keys to locate the sample on the image. **Show C** opens the measured channel. With calibration, **Scale bar PNG…** creates a separate RGB illustration with 8 bits per channel and a horizontal X scale bar.

## Measure saved masks

1. In **Objects → Masks → Automatic**, select one or more objects on a tile. Switch to **Features → Measure selected…**. To process a whole dataset, use **Results → Measurements → Measure all…**.
2. Choose the metrics. A background job reads exact v3 masks without repeating the object search. Each row is identified by its tile and object ID. An ID can occur on multiple tiles.
3. In **Results → Measurements**, choose a report version. Filter by pixel area, circularity, source edge or status. Double-click a measured row to open its mask. **Export CSV and Excel…** creates a new `MaskMeasurements_001` folder with visible rows in `measurements.csv` and `measurements.xlsx`, plus methods, filters and provenance in `manifest.json`. Reset filters to include every row.

Reports under `measurements/Extended/MaskMetrics_###` have independent project references and checksums. Changes to the active measurement, masks or sampled inputs make a report stale. Previous versions remain readable. The original CSV, six classifier predictors and manual labels are unchanged.

**Conventions.** Pixel centres use zero-based source coordinates. Area counts mask pixels. Perimeter sums exposed cell sides including hole boundaries and is orientation-dependent. Consequently `4πA/P²` approaches 0.617 for large raster disks. Maximum and minimum Feret diameters use the convex hull of cell corners. The angle is counterclockwise from X, Y up, in [0°, 180°) and is blank for tied maximum directions. Physical units require a recorded calibration.

Intensities come from the matching original TIFF or saved raw tile and include valid zero samples. Missing originals yield geometry only. Missing exact masks produce a skipped row with a reason. Even-sized medians average the two middle samples. The sample standard deviation is blank for one sample. These conventions, centroids, angles and perimeters can differ from ImageJ. In a clean ImageJ 1.54u9 process, use **Plugins → Macros → Run** with the [synthetic reference macro](tools/imagej_mask_reference.ijm). Its expected values are analytical predictions. The [headless ImageJ check](tools/check_imagej_reference.py) runs the Java API on four synthetic rectangles and six ROIs in both directions. It checks for expected differences in median, sample deviation, Feret angle and calibrated shape metrics.

**Nuclei and cells.** Microscopy bundles also include `extended_measurements.csv`. Join to the existing `objects.csv` by `instance_id` in the same bundle. Region and TIFF edge flags are separate. The manual pixel count is unknown without a separate manual-addition mask.

New reports that include Feret measurements support **Show Feret…**. The equivalent ellipse preserves area and the axis ratio from second moments of full pixel cells. Roundness is the minor/major ratio. The intensity-weighted center is undefined for zero total signal. Mode takes the smallest tied value. Skewness and excess kurtosis use population central moments and are blank for constant signal. The export manifest lists the objects hidden by filters and the corresponding reasons.

## Measurements and execution

Use **Models → Pixel map → Train pixel model** or open **Pixel class map…** in **Objects → Masks → Automatic → Search settings** to train a separate pixel forest from reviewed exact masks. Choose the datasets, foreground classes and number of trees. Particle and fiber start selected. The model samples candidate background away from measured masks. To get a class PNG and color overlay, select a dataset and an active tile, then click **Apply pixel model**. Models and predictions are stored in `pixel_segmentation` under the project. The output is a semantic map with no independent test score.

Large complete objects may be reduced to fit a model tile. v3 measurements use the native crop at source scale. `Area` is measured in source pixels; calibrated `Area_um2 = Area × (µm/px)²`. `Aspect_Ratio` is major/minor mask axis and is dimensionless. It is not curved fiber skeleton length divided by thickness. `Endpoints` counts skeleton endpoints; `Branch_Points` retains the definition of branching pixels.

In **Preparation**, **Source channel** shows the selected TIFF channel and plane. **Filtering** shows the grayscale result of the enabled filters. **Protective mask** marks white regions to protect during tiling. Filtering, top-hat normalization and Otsu run on the entire plane. **Display resolution** sets a long-side limit of 2400, 4000 or 6000 pixels for all three previews. **View at source resolution** or **1:1** opens the selected layer at one source pixel per physical display pixel. Use **Fit to window** for the whole TIFF. The **Source pixels** setting keeps the visible area at its original resolution up to the viewer's memory limit and renders a higher-detail overview for larger areas. The status shows the rendered size. The first high-resolution request for a calculated layer may run the filters again and save two full-size TIFFs for reuse.

**Combine channels…** uses one plane of the selected image. Enable channels and set their display colors, brightness gains (0–1600%) and opacities (0–100%). The tool adds the colored contributions and clips each RGB component. The preview is sampled for responsiveness. **Save full-resolution composite…** exports RGB8 at the source width and height. TIFF can retain supported physical pixel sizes. PNG and JPEG are available for images up to 32 MP.

In **Tiles**, use **Overview** to find the crop, **Model** to check the model canvas, **Native** to inspect the source-scale grid and **Tile mask** to check valid pixels. White in the mask marks pixels that belong to the tile. **Display resolution** offers long-side limits of 2400, 4000 or 6000 pixels. **Saved pixels** loads the file grid up to 32 MP. **1:1** on the map requests the detailed boundary map. Click **Edit tile…** above the image to open the editor and find **Drawing cursor** below the tool selector.

**Settings → Appearance** controls the starting cursor in both editors and the interface scale. Automatic grows text and controls with the main window. Choose a preferred scale from 100% to 200% in addition to Windows scaling. The interface temporarily reduces it in smaller windows to keep controls in view. The brightness and contrast tool shifts and stretches a clipped linear display interval. Gamma is nonlinear, while bilateral and white top-hat use neighboring pixels. Display levels apply to the view and displayed-image export.

**Settings → Appearance → Colored buttons** is on by default. Some buttons use green for adding or confirming, red for deleting or rejecting, and blue for saving. **SAM +** is green, **SAM −** red and **SAM box** blue. Brush and Contour use purple, Eraser and Clear use amber, and the main run button is teal.

For neutral buttons, clear the checkbox and click **OK**. The change applies to all open windows and persists across sessions. The active button stays highlighted, and icons and the + and − signs remain visible. Masks, SAM points and class swatches keep their colors.

Long operations run in a separate process. **Stop** requests cancellation at a safe checkpoint; the current indivisible filter operation can take time to finish. Incomplete outputs are not presented as complete measurements. Project settings, stages, annotation versions, and current results survive reopening. A second window cannot mutate the same project. Changed annotations or active tiles block export of stale results. Zero detected objects produce a new CSV with headers.

## Connected masks and noise removal

In **Objects → Masks → Automatic**, select one mask and choose **Edit as one object** or select several and choose **Connect into one mask**. The editor zooms to the selection. Suggested endpoint pairs use distance and outward direction; choose another pair in the lists or with **Pick ends A / B**. **Follow image signal** finds a minimum-cost path in the cyan search rectangle; **Straight connection** draws directly. Inspect the pink preview, then **Add previewed connection**. Changing ends, method, width or search margin requires another preview. Only the bridge is thickened.

Use **Brush (B)** and **Eraser (E)** for freehand corrections. **Pan (H)**, wheel zoom, **Zoom to selection**, **Show original mask**, and **Ctrl+Z / Undo mask stroke** support inspection. Widths are odd **1–101 native px**, search margin **4–256 px**. To enter a width such as 21, select the number with Ctrl+A, type it and press Enter or leave the field. Fields reflow and the parameter area scrolls in narrow or enlarged interfaces; Save and Cancel stay below it. The mask-editor factory catalog v1 sets connection width **3**, brush width **7**, and margin **48**. Routing is limited to **1,000,000 ROI pixels**, the editor to **32 MP**. Additions cannot leave active ownership or touch an unselected mask, even diagonally.

**Select all masks (Ctrl+A)** checks all objects on the current tile. **Edit separately, keep IDs** keeps each object ID and lets an eraser stroke affect all checked masks. In **Brush target**, choose one ID for a freehand continuation or **Across touched masks** to stamp the brush where its center passes over each checked mask. Additions must avoid other masks and padding. A save creates one measurement version and requires every edited mask to remain nonempty and 8-connected. Recheck the manual classes of changed objects.

**Save connected mask** requires one nonempty 8-connected component. It publishes a new Measurement version, recalculates all six predictors and calibrated area, and requires review of the new object’s manual class. Otsu does not split the accepted mask again in that version. Paths, widths, input hashes and manual additions are recorded; additions remain pink in Masks after reopening and later unions. Native/model intensities and YOLO files stay unchanged. Grayscale crops preserve actual intensities, so a binary bridge can look dark there. The bridge is a manual reconstruction, not observed biological evidence.

**Delete selected masks** removes selected noise objects from the current CSV, masks, crops, labels, charts and training export. Press **Ctrl+Z** in the mask list or choose **Undo last mask change** to restore the parent version with its exact masks and reviewed class assignments, even after deleting every object. Other IDs and labels remain intact. Original versions stay on disk. A full new measurement starts segmentation afresh: removed noise can return and manual bridges are not blindly transferred to changed inputs. Ordinary **Merge without a bridge** still groups exact masks with their gaps. **? / F1** explains controls, factory values, limits and recovery.

## Verification

Panel headers provide a **Detach or return panel** button. Double-click a docked header to open a separate resizable window; double-click either its system title or panel header to maximize or restore its previous size. Use the return button to dock it again, or **Panels** to reopen hidden panels. Closing cancels unfinished dragging and retains the loaded view. Tile navigation in **Objects** uses graphic arrow buttons with **Previous tile / Next tile** tooltips.

Run from the repository root in a dedicated PowerShell session. Use a fresh temporary project for the window check. Omitting `--project` can open or create the default project. Offscreen mode still uses Qt preferences. See [verification and launcher checks](docs/agents/application.md#development-and-verification).

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
$python = (Resolve-Path '.\.venv\Scripts\python.exe' -ErrorAction Stop).Path
& $python -B -m unittest discover -s test -p 'test_*.py' -v
if ($LASTEXITCODE -ne 0) { throw 'Regression tests failed' }

$smokeDir = Join-Path ([IO.Path]::GetTempPath()) ('SoLoData-smoke-' + [guid]::NewGuid().ToString('N'))
$smokeProject = Join-Path $smokeDir 'project.json'
& $python -B .\app.py --smoke-test --project $smokeProject
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $smokeProject -PathType Leaf)) { throw 'Smoke test failed' }
```

The complete application guide, parameter reference, settings recovery and keyboard shortcuts are available offline through **Help / F1**. See the [SoLoData release notes](docs/SOLODATA_RELEASE_2026-11-11_RU.md) for the current publication. Scientific images, derived examples, local audit reports and verification artifacts remain local and are excluded from this public repository.

Objects → Gallery → Export training CSV / Excel also exports a styled Training worksheet (.xlsx), including reviewed objects, numeric features, manual classes, boolean Reviewed and provenance. Select the format in the save dialog. Reviewed indicates an assigned manual class. The workbook is accepted by Models.

## Measure cells or nuclei in one TIFF plane

1. Select a project image in **Data** and click **2D Microscopy…**. Open **Region**, select a zero-based channel and plane, and set the region of interest (X, Y, width and height in source pixels). Click **Apply region**. Each export covers one region of the source image and one layer of either nuclei or whole cells. It saves its measurements separately from the fiber workflow.
2. Draw and edit masks in **Annotate**, use SAM prompts or **Accept AIS proposals as drafts**, or click **2D Microscopy → Import instance mask TIFF…** in an empty region. An external map must be a single-channel `YX` TIFF with top-left origin and the exact width and height of the open region. Use nonnegative 8-, 16-, or 32-bit integers, 0 for background and a separate positive ID for each instance. Import keeps the original pixel grid without resizing. If the region exceeds the import limit for number of instances, open a smaller region and crop the label TIFF to match.
3. Inspect each boundary and hole, correct the mask if needed, and click **Confirm mask** to move to the next unreviewed object. Adjacent masks may share a boundary. Each pixel can belong to only one instance. Check **All shapes and background reviewed** only after inspecting the whole region for missed objects and confirming every shape. Use **Save draft** or **Ctrl+S** to continue later. Microscopy drafts are stored under `annotations/<source>/Microscopy/Annotation_*` in the project. Automatic restore and **Open saved version…** use drafts from the current editor mode.
4. Choose **Nucleus** or **Cell** for the entire layer, click **Export microscopy measurements…**, and select an existing destination folder. SoLoData saves a new `Microscopy_001`-style bundle with the native crop saved as TIFF, an exact `uint32` instance TIFF, a per-object CSV of confirmed shapes and a manifest describing source, region and review coverage. Use `known.tif` to distinguish reviewed background from unreviewed or excluded pixels. Area uses native px². With usable OME/ImageJ calibration or a positive manual pixel size from **Settings…**, the CSV also reports µm² using the product of the X and Y pixel sizes. Intensity statistics use the original selected-channel values. The manifest identifies the input format even when the exported crop is TIFF. `touches_region_edge` flags masks that reach the region boundary.

**Percentile contrast for display and SAM** starts enabled. It maps the 1st and 99.8th percentiles of the region to the ends of the 8-bit display/model input range while retaining native values for measurement. Compare both inputs when checking a model on a new acquisition. The default microscopy model profile is µSAM `vit_b_lm`. To use automatic instance segmentation (AIS) with LM Generalist v4, select its local checkpoint and matching instance decoder in **Model**. An AIS result still needs shape review. The phase-contrast PhC-C2DH-U373 series appears in the v4 training list. Independent series are needed to evaluate transfer. [µSAM v4 training datasets](https://github.com/computational-cell-analytics/micro-sam/blob/main/doc/datasets/lm_v4.md)

If the LZW codec is unavailable, the built-in reader supports a single-plane black-is-zero grayscale `YX` source with top-left origin and `uint8` or `uint16` pixels within the 64 MiB full-series decode limit.

## Fiber library and synthetic tiles

1. In Objects → Masks → Manual or SAM, confirm the mask and the Fiber class. Under More editing options, save one fiber, check several or enable saving on confirmation. Each project has its own library of isolated, intact fibers.
2. Open Synthetic tiles from the editor’s Dataset tab or Models → SAM masks. Start with noise or a copy of the current region. Lift an existing fiber into a layer to rotate it and inspect its restored background. To cross a stationary fiber, lift it and lock its layer.
3. Drag and rotate layers, apply an independent random angle to each selection or target two axis positions and a crossing angle. Save one tile or a seeded batch. Each `synthetic/Generation_NNN/` stores its inputs, recipes and full per-fiber masks including shared pixels.
4. Before freezing a training snapshot, explicitly select a generation and a maximum share. Only donors and observed backgrounds from training sources are eligible. Synthetic training is off by default. Keep `mask_library/` and `synthetic/` with the project. Keep generated TIFFs out of experimental acquisitions.

See the [integration plan and crossing evaluation protocol in Russian](docs/SYNTHETIC_DATA_PLAN_RU.md). Improvement on independent real images remains unverified.

## SAM masks and native training annotations

By default, a prepared tile opens in the annotation view only. In the embedded editor, open **Region** and check **Show tile without overlays** to compare the mask with the same region and pixel variant in a second view. Uncheck it to hide that view. Your annotations are preserved. **Previous tile** and **Next tile** move between active tiles in the dataset and save the current draft before switching. The class selector shows the overlay color of each class. Use **Ctrl+Z** after **Delete object** to restore its mask, label and review status. Open the guide with the **Help** button or **F1**.

**Settings → Mask editor → Annotate at native tile size** opens prepared tiles without padding or reduction. Leave it off for a consistent square canvas.

**Settings → Mask editor** also has two independent options for comparing and saving variants, both off by default. In the embedded editor, use **Region** for comparison and **More editing options** for saving on both tiles. Changes here apply to the current editor session.

- **Compare before and after filtering** shows the original and active tile together with linked zoom and pan. SAM and drawing use the Editing pane. **Edit the other tile** saves changes and swaps the panes. Each variant shows its own objects. In **Before · masks** and **After · masks**, show or hide all masks or check individual objects. Visibility has no effect on exports.
- **Save on both tiles when confirming** transfers the selected object when you click **Confirm mask and class**. For a one-time transfer use **Save selected mask on both tiles**. Both drafts retain the exact pixels, holes, name, class and review state. A draft stays a draft. Repeat the transfer after edits. Ctrl+S, undo and deletion apply to the working variant.

The editor checks the region, channel, plane, active version and valid pixels. It preserves other objects and reports overlaps, excluded pixels and independent edits. Prompts, pending SAM proposals and background review stay local. Review the second background separately. **Export dataset…** includes both reviewed variants in one split group. The built-in fine-tuning snapshot still counts overlapping native regions only once.

For existing tiles, **Tile pixels** in the mask editor selects **Processed / active tile** (default) or **Original (no filters)**. Selecting a prepared tile displays its region automatically. Switching the pixel variant reloads that region. Original uses the saved tile boundaries and active validity mask; filters still determine the partition, and boundaries are not recalculated. It reads the associated raw export or the project source TIFF with its recorded channel/plane and original bit depth. Active intensity edits are bypassed; active validity cuts remain. Drafts and exports preserve the chosen variant. Missing or changed originals report an error. Reviewed masks from either variant can be published with exact geometry; measurement intensity crops use the active dataset tile.

For an active tile, open **Objects → Masks**. Use **Region** to choose the tile pixels. To start with existing measured masks, choose **Dataset → Import measurement masks** in **Manual** or **SAM**. Review the imported masks before using them for training.

For a source TIFF, open **Data → Mask editor…**, set **Region**, click **Apply region** and choose a task above the image.

**Steps** toggles live guidance and **Show me** highlights the next control without activating it. For manual drawing, click **Draw contour**, mark the edges, press **Enter** and click **Use contour**. To paint, start with **New object**. Review controls appear once a draft exists. **More editing options** groups merging, missed objects, unresolved crossings and the comparison key.

### Choose a SAM mode

Open **Objects → Masks → SAM** for a prepared tile. For a TIFF, choose **One object with SAM** or **Automatic masks** in the editor or expand **SAM**. Select a model and click **Use installed weights**. The description beside **SAM mode** explains the current choice.

| SAM mode | How to use it |
|---|---|
| **Interactive prompts** | Mark one object with **SAM +** or frame it with **SAM box**. Mark excess areas with **SAM −**. |
| **AMG** (Automatic Mask Generation) | The model samples points across the region and proposes masks for multiple objects. **Model → AMG grid per side** sets the density of the prompts. |
| **AIS** (Automatic Instance Segmentation) | A matching instance decoder separates objects automatically. This option requires the `vit_b_lm` profile and its decoder. |

In **AMG** or **AIS**, click **Annotate → Generate mask** without adding prompts. Review each proposal before adding it to the draft.

### Choose the grid for manual annotation and SAM

Open **Region → Annotation grid** to change the grid in this editor. Both comparison views follow the selection.

- **Model grid** is the default for full v3 tiles. Each tile opens on the same square canvas saved during preparation. The app pads the selected processed or original image with zeros on the right and bottom to make a square, then reduces it if needed. For example, a 1024 × 768 tile on a 512 × 512 grid occupies 512 × 384 pixels, with 128 rows of black padding below.
- **Native** shows fine detail at the original resolution. Cropped regions, TIFF sources, missing or inconsistent transforms and model grids above 4096 × 4096 use Native. Tiles over 4096 native pixels on either side open as a region. SAM accepts up to 4,194,304 input pixels (2048 × 2048). Choose a smaller region if needed.

On the model grid, SAM receives the square image and matching point or box coordinates. The app maps its proposals back to native pixels and excludes padding. Brush width, box dimensions and manual edits stay in native pixels. Downsampling can hide thin ends or holes. Return to **Native** to inspect these details before confirming a mask.

Training accepts different native tile sizes. Drafts and single-region exports preserve native pixels. Dataset export uses a shared square by default. The SAM1 trainer resizes the image for the encoder and checks the prediction against the reviewed mask on known native pixels. The **Annotation grid** control changes the image you annotate and send to SAM. Training keeps its own preprocessing.

### Review and save masks

Click **Region** beside the image selector to show the pixel source and coordinates. For a TIFF, choose its zero-based channel and plane. To open a TIFF region or change the current region of a tile, set X/Y and width/height and click **Apply region**. The initial TIFF region is up to 2048 × 2048 px. You can open a region of up to 4096 px per side. Reading retains native uint8/uint16 values and ownership. A TIFF that cannot be memory-mapped is refused if decoding its complete series would exceed 64 MiB. Native PNGs above 32 MP are refused because PNG requires full decoding even for a small region. Use a separately prepared suitable TIFF or a supported active native tile.

Use the brush, eraser or SAM prompt tools above the image. The brush and eraser show the affected pixels during a drag. A SAM box shows its width and height in native pixels. Release to finish or press **Esc** to cancel a drag. With **Preview after each prompt** on (default), a positive click or box starts interactive segmentation after a short pause. Guide one object at a time. Add a negative point on a neighbouring object to refine the cyan mask. With a SAM point or box tool, right-click near a point to remove only the nearest one without opening a menu. **Clear prompts** removes all points and the box. To enter a batch of points, turn off **Preview after each prompt**, add the points and click **Generate mask** once. For custom weight paths or a compatible GPU environment, use the **Model** tab. **Dataset** holds annotation import, export and fine-tuning controls.

New annotation objects receive permanent numbers such as **Object 1**. Select an object and use **Rename** or **F2** to label it. Clearing the name restores the numbered label. Names travel with object UUIDs and class IDs in draft and export files.

Applying the same open region keeps the current edit history and prompts. When leaving an edited region, the editor saves the draft. A save error leaves the region open. Under **Region**, **Previous region** returns to the earlier location and restores its latest compatible saved draft after checking the image and validity.

Use **Draw contour**, close with **Enter** or a double-click and choose **Use contour**; **Esc** clears an active contour. **Brush (B)** and **Eraser (E)** edit the selected object's exact mask with an odd width of 1–101 native px (factory 7). **Select object / Pan** selects a mask or moves the image. **Ctrl+Z** undoes an annotation action, **Ctrl+Shift+Z / Ctrl+Y** redoes it and **Ctrl+S** saves. The active contour has its own undo. Choose one of the six stable classes, inspect the mask and holes, then **Confirm mask and class**. Changing pixels or class clears the review and complete-region confirmation. **Exclude pixels from training** marks ambiguous pixels in red. They stay unknown in training, even when the region is fully reviewed. **Clear pixel exclusion** makes them available for annotation again. A negative SAM point only guides the current object mask.

Saving creates immutable `annotations/<image>/Training/Annotation_001` versions containing the native image, exact masks and provenance. Reopening requires matching image bytes, validity, channel, plane, region and active version. An unreviewed draft, a SAM proposal and a reviewed object are different states. In a partial region, pixels outside reviewed objects remain **unknown**, including holes; they are not automatic background. Mark **Entire valid region reviewed (background is known)** only after reviewing the entire valid region. Ignore and invalid pixels remain unknown.

**Export this region…** creates a separate `Training_export_001` folder with native `image.tif`, exact uint32 `instances.tif`, `objects.csv`, `valid.tif`, `ignore.tif`, `unknown.tif` and `manifest.json`. It includes only reviewed objects, preserves holes and stores class IDs separately from instance IDs: instance 0 is background storage, while particle class ID is also 0. Use the coverage/unknown masks during training. This image-mask export is separate from the numeric feature table used by Models.

**Export dataset…** collects reviewed objects from the latest saved revision compatible with the active pixels of each region and pixel variant. The U-Net export provides `foreground.tif` for binary segmentation and `instances.tif` for instances. Exclude `unknown.tif` pixels from the loss. The object table links classes, bounding boxes, images and instance masks for classification. The Mask R-CNN export uses COCO with RGB images, known background and `category_id = class_id + 1`. Check the coverage counts in the export summary.

By default all dataset images and masks (TIFF and COCO) share one square. A 241 × 956 tile on a 1024 grid becomes 1024 × 1024. Black padding goes on the right and bottom with `valid=0` and `unknown=1`. Full tiles use the selected version’s prepared PNG and the saved transform for masks. A source region or a variant with no matching PNG is rendered from native pixels. COCO keeps fully reviewed prepared tiles intact. Exclusions restrict COCO to reviewed rectangles. For mixed grids, smaller tiles receive extra right and bottom padding to the largest prepared side (`outer_padding_ltrb`). Without a prepared grid the project tile size applies.

When multiple native pixels map to one output pixel, centre sampling can miss a thin object entirely. The exporter then projects that mask’s native pixel centres onto free valid pixels at the saved scale. See `projected_object_ids` in the manifest. If no eligible pixel remains, the exporter reports the object in `lost_object_ids`, omits it from the object tables and excludes that region from COCO. Check `no_known_pixels` before training. The grid never grows to fit an object. Use native export to preserve exact boundaries.

In the padded v2 dataset, `image` replaces `native_image` in the manifest and object table. See `export_side` and each region’s `export_transform` in `manifest.json`. Object coordinates and areas refer to exported pixels. For native v1 files and exact region reimport, enable **Settings → Mask editor → Export dataset at native size**. This choice is independent of the annotation grid. Native COCO images may be cropped to fully known rectangles.

Overlapping regions and pixel variants are retained as separate examples. In `manifest.json`, `overlaps` counts shared valid pixels and differences in foreground on jointly known pixels. The `repeated_masks` list identifies identical masks and flags conflicting classes. Use `split_groups` to keep each group together when dividing data for training and testing. Confirm groups marked `requires_group_confirmation` from your source records.

In **Dataset**, **Ready for measurement** counts masks confirmed with a class. Resolve any reported conflicts in the editor before publishing. If existing measurements would be replaced, review the affected IDs and masks before confirming. Cancelling keeps the draft open. **Publish reviewed objects (N)** accepts a current active native tile inside the project, up to 32 MP. TIFF-source regions can be saved/exported directly. Each published object must be a nonempty 8-connected component within validity and outside Ignore, without overlapping or touching another object, including diagonally. Existing stale measurements require recalculation or a matching active tile version. Publication preserves accepted binary pixels without Otsu/local thresholding, recalculates all six predictors and calibrated area where available, and creates another Measurement version with authoritative classes in `manual_object_labels.sqlite3`. Unchanged objects retain their labels; unchanged linked annotations retain measured IDs. Native image intensities and YOLO files are unchanged.

**Local SAM proposals (optional)** uses a separate worker environment and local checkpoints. EfficientSAM · ViT-Tiny, SAM 2.1 Hiera Small, Hiera Large and SAM 3 · Meta accept points and boxes. EfficientSAM accepts six points or a box plus four points. The SAM1 profiles `vit_b`, `vit_b_lm`, `vit_l` and `vit_h` run **Interactive prompts** and **AMG** through `segment-anything-py` without loading μSAM. In the editor, choose **μSAM · vit_b**, **μSAM · vit_b_lm**, **SAM1 · ViT-L** or **SAM1 · ViT-H**. Fine-tuned weights produced by SoLoData use the matching ViT-B profile in interactive mode. AIS uses the separate `vit_b_lm` instance decoder and runs its watershed in SoLoData without loading μSAM. Add positive or negative points or a box and choose **Generate mask**. In AMG and AIS, choose **Generate mask** directly. Cyan masks are temporary proposals. Inspect or edit one, choose **Add to draft**, assign its class, then confirm review. Review requires an explicit confirmation regardless of the confidence score. SAM accepts up to 4,194,304 input pixels (2048 × 2048). Smaller regions help reduce memory. The editor converts selected uint16 with `>>8` and repeats it into RGB for model input and display. Automatic AMG and AIS additionally use per-channel min–max normalization, which is recorded in provenance. Scientific native pixels remain intact.

**SAM 3 setup on Windows.** SAM 3 appears in the model list when the editor opens and finds its local weights and configuration. The suggested installation below uses `.sam-models/sam3` in the application folder. A previously saved SAM 3 checkpoint folder also works if it contains the required files. Sign in to Hugging Face and request access to the model. [Meta’s SAM 3 model page](https://huggingface.co/facebook/sam3)

From the application directory, install the CUDA worker. After access is approved, sign in to the same account locally and download the weights and configuration into one folder.

```powershell
.\tools\install_sam3.ps1 -Python 'C:\path\to\Python311\python.exe'
.\.sam3-env\Scripts\hf.exe auth login
.\.sam3-env\Scripts\python.exe .\tools\sam3_weights.py .\.sam-models\sam3
```

After installation, reopen the editor, select **SAM 3 · Meta** and click **Use GPU environment**. For the suggested installation, click **Use installed weights**. To switch to another local copy, select its folder using **…** beside **Checkpoint**. On a visible tile, select **SAM positive point**, click inside an object and choose **Generate mask**. The proposed mask appears in cyan. To refine it, place a negative point on an unwanted part and request the mask again.

**SAM1 setup on Windows.** Install the SAM1 worker from the application directory. This environment runs interactive SAM1, AMG and AIS without importing the μSAM dependency stack.

```powershell
& .\tools\install_sam.ps1 -Python 'C:\path\to\Python311\python.exe' -Backend sam1 -Device cuda
```

CPU installs use `.sam-env` with PyTorch 2.14.1 / torchvision 0.29.1. `-Device cuda` creates the separate `.sam-gpu-env` with PyTorch 2.14.1 / torchvision 0.29.1 and CUDA 13.0, including NVIDIA Blackwell support, and tests actual GPU operations. `-EnvironmentPath` selects another folder. `-Backend micro_sam` adds μSAM 1.8.14, `-Backend sam2` installs a fixed SAM2 source revision with its optional CUDA extension disabled, and `-Backend all` includes both. Packages and weights are installed separately. [Official PyTorch versions](https://pytorch.org/get-started/previous-versions/) specify the CUDA build; [SAM2 installation](https://github.com/facebookresearch/sam2/blob/main/INSTALL.md) recommends WSL on Windows, so verify the selected native runtime.

To run SAM 2.1 on the GPU, choose **SAM 2.1 · Hiera Large**, then click **Use GPU environment** and **Use installed weights** and request a proposal. The button selects the installed `.sam-gpu-env` and `cuda`; enter Worker Python manually for another environment. Unavailable CUDA reports an error. Result provenance records the actual device, GPU name, precision and peak memory. Factory defaults remain CPU. A larger model uses more memory and does not guarantee higher accuracy on a particular specimen.

During interactive EfficientSAM, SAM 2.1 or SAM 3 segmentation the editor keeps one model loaded on the selected device. After the first proposal, another point or box on the same region reuses the image features. Opening a new region computes its features with the loaded model. Click **Cancel SAM** or close the editor to release the memory.

For weights already installed, choose a profile and **Use installed weights**. This searches the project folders `models/sam`, `models`, `.sam-models`, then the application's `.sam-models` folder. A `vit_b_lm` decoder is selected from the same folder. The button selects paths without downloading or starting inference; missing files leave the current selection intact. Use **…** beside Checkpoint for other compatible local weights. Only the profiles above are supported, not arbitrary neural-network architectures.

For EfficientSAM, SAM1 and SAM 2.1, download weights explicitly with **Download official weights…**, or replace the worker path in these commands:

```powershell
& '<SAM_PYTHON>' .\tools\sam_models.py vit_b .sam-models
& '<SAM_PYTHON>' .\tools\sam_models.py vit_l .sam-models
& '<SAM_PYTHON>' .\tools\sam_models.py vit_h .sam-models
& '<SAM_PYTHON>' .\tools\sam_models.py vit_b_lm .sam-models
& '<SAM_PYTHON>' .\tools\sam_models.py vit_b_lm .sam-models --decoder
& '<SAM_PYTHON>' .\tools\sam_models.py sam2.1_hiera_small .sam-models
& '<SAM_PYTHON>' .\tools\sam_models.py efficient_sam_vitt .sam-models
& '<SAM_PYTHON>' .\tools\sam_models.py sam2.1_hiera_large .sam-models
```

Select downloaded checkpoints/decoder explicitly. Inference stays local and does not silently fetch weights or transmit images. Model paths, worker Python and device are remembered in `models/sam_settings.json` when a request starts; external checkpoints must be copied separately when moving computers. **Cancel SAM** stops the worker and leaves the annotation draft available. For dependency/checkpoint errors or out-of-memory, save the draft, inspect the error and `jobs/SAM_001/worker.log`, then retry on CPU or with a smaller region. Worker failures attempt to save annotations; verify saving succeeded. Changed inputs invalidate late proposals. Help/F1 and both **?** buttons explain these steps in English, Russian and Hebrew. A successful model run does not establish segmentation accuracy on these fibers; validate against expert masks.

**New object** starts a separate instance; **Delete object** removes only the selected annotation from the current session and can be undone. Saved drafts also retain unaccepted SAM proposals separately; reopening loads the recorded source/tile region after checking its active version. Pending proposals are excluded from training export and measurements until accepted and reviewed; accept/review or reject them before marking the region complete. Undo/Redo uses the current proposal's edit history when present, otherwise annotation history. Annotation undo history is bounded to 128 MiB; save a new version before extensive edits.

To compare work with the base and trained weights, choose the same object and region on a source held out from training. Keep the pixels, model profile, device and preview setting the same. Save a blank draft before the first attempt. Use **Open saved version…** to return to this blank version before the second attempt. Enter the same optional **Comparison key** in **Annotate**, for example `R02-fiber-1`. Start each attempt with fresh prompts, check the resulting boundary and use **Confirm mask** when satisfied. Class assignment is optional. Save every attempt with **Ctrl+S**, including unfinished attempts.

**Dataset → Export annotation effort CSV…** saves the current draft if it has changed and writes one row per recorded attempt in the project's saved `feedback.json` history, including rejected and unfinished attempts. The CSV counts point additions and removals, prompt clears, boxes, brush and eraser strokes, and undo and redo actions. Brush or eraser gestures that leave the mask unchanged are counted too. It records the prompts sent with each request separately, with the checkpoint hash and candidate run where available. Event timestamps and measured gesture durations help trace the workflow. The elapsed interval can include waiting and pauses. Older drafts lack action counts. Use the CSV to compare work in the editor and **Validation comparison** to compare mask accuracy.

**Download official decoder…** explicitly downloads the separate `vit_b_lm` AIS decoder. **Cancel SAM** also requests cancellation of weight downloads; a stalled network read can delay it until the 30-second timeout. Partial temporary downloads are removed and existing weight files are preserved. Select another destination if the files already exist.

In AMG, **AMG grid per side** and **AMG batch size** both accept 1–64. Factory values are 16 and 4. A 16 × 16 grid samples 256 prompt positions before mask filtering. A denser grid increases work without guaranteeing better segmentation. A smaller batch reduces simultaneous work. If memory runs out, reduce the batch, grid density or region and retry.

At most `min(256, floor(128 MiB / N))` automatic proposals reach the editor. `N` is the larger pixel count of the SAM input and the native region. A 2048 × 2048 tile on a 512 × 512 grid therefore allows 32 masks. With both grids at 512 × 512, the limit is 256. Check `total_proposals` and `omitted_proposals` for truncation. Inference may need more memory. The uint32 training export can contain more reviewed instances.

The result status shows **Returned / Omitted by memory limit**. A truncated list is only a subset; inspect the whole region or process smaller regions before confirming known background. Accepting all displayed proposals does not prove that every object was found. **B / E / H** select Brush / Eraser / Pan when the image viewer has focus, leaving model-path text entry available.

Imported prepared tiles may not identify the original TIFF or experiment. Export remains available and preserves the dataset identity, recorded source metadata and any unknown source/experiment IDs, in `source_identity` metadata, including the `requires_group_confirmation` flag. Before a future train/test split, confirm source or experiment groups from acquisition records; never substitute `dataset_id` for `source_id`. `contains_synthetic_signal` records intensities drawn with `paint_signal` in an active tile edit, not observed biological evidence; painting annotation masks leaves native intensities unchanged.

For TIFFs, Channel/Plane select indices within their metadata; native tiles show locked recorded source indices. Reopening annotations restores their source/tile, Channel/Plane and X/Y/Width/Height to the saved region.

Malformed annotations, exports and SAM worker responses are rejected before they can silently change masks or review status. The worker protocol binds native boolean masks and finite scores to the exact request; scores may exceed 1 and never grant expert review. Keep an intact draft and inspect the job's `worker.log` if a response is rejected. The main application Python remains unchanged; optional model dependencies run in their separate environment.

The training editor follows the main interface scale and fits the available screen. Resize/maximize it, drag the image divider or scroll its control panel to reach SAM; native coordinates and mask pixels are unchanged.

### Train segmentation from corrected masks

In **Annotate**, inspect the outline and holes, then choose **Confirm mask**. Shape review is enough for binary segmentation. Keep using **Confirm mask and class** with one of the six classes for class training and measurement publication. For two touching objects assigned to one mask, select it, choose **Split with a line**, and draw across the contact. Both children together retain every original foreground pixel. For crossing fibers, choose **Trace one crossing fiber**, match the stroke width to that fiber and trace it end to end. Mask pixels under the stroke, including the crossing, go to the first fiber. The rest form the second instance, which can appear disconnected in projection. A disconnected instance can be reviewed for segmentation training. Measurement publication requires one 8-connected component per object. With either tool, inspect both colors before clicking **Confirm separation**, then review each child. If ownership at a crossing cannot be determined from the image, mark **Unresolved crossing**.

Save corrected and unchanged reviewed cases. **Reject proposal** records an unusable suggestion. Use **Confirm false positive** when the entire proposed mask misses the object you asked for. Saving this decision makes the verified pixels available as a negative example for a later fine-tuning run. If the proposal covers part of the object, correct its mask instead. For a missed object, draw the mask, mark the miss and review the shape. To review existing measurement masks, open the corresponding native tile and choose **Dataset → Import measurement masks**. The saved measurement version and exact mask identify the origin of each imported shape.

Use **Models → SAM masks → Training and validation…** to open the trainer directly. From **Models → SAM masks → SAM data and fine-tuning…**, click **Train segmentation model…** on the **Dataset** tab. You can also open the same tool on **Dataset** while editing masks. Before creating a snapshot, choose **Experiment groups…** and give TIFFs from the same experiment the same name. Leave unknown membership blank. Save the groups and check readiness. Each snapshot records which grouping version it used. If a later assignment joins previously separated groups, the next snapshot reports a conflict. Check how many masks come from distinct TIFFs and experiments, how much coverage is known, and which examples were skipped. **Create snapshot** freezes the eligible native pixels, review coverage, source groups and simulated point prompts. This trainer selects one eligible view of overlapping native pixels. Three independent groups allow separate training, validation and test groups. For fewer sources, **Allow within-source demonstration** requires distinct regions.

Install the optional training environment once from the application directory. Choose an existing SAM1 ViT-B base (`vit_b_lm` or `vit_b`) and a device in the training window, then click **Start batch**.

```powershell
.\tools\install_segmentation_training.ps1 -Device cuda
.\.venv\Scripts\python.exe -m tools.segmentation_training --help
```

**Validation comparison** evaluates the candidate and its fixed pretrained base on the same held-out sources and simulated clicks. Inspect Dice, IoU, boundary F1 (two native pixels by default), and performance on thin ends, holes and contacts. Open the final test only for a declared final comparison. Activation and rollback are explicit actions. Project outputs are versioned under `models/segmentation/`. Software verification used synthetic data on the GPU and in the editor.

[SoLoData Studio](https://github.com/snickolay97/SoLoData-Studio) is a standalone offline editor for neural networks and dataflow graphs. Access to its private repository requires an invitation.
