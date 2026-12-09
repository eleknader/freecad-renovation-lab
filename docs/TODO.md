# Lifecycle interface and implementation plan

## Current starting point

Renovation Lab works inside FreeCAD's **BIM** workbench. It supports named phases, editable versions of hosted windows, wall-opening change previews, phase quantity summaries and IFC4.3 snapshots. The lifecycle commands can add and close rectangular openings, fit windows in them, and remove windows while keeping or closing their apertures. [Current workflow](lifecycle-workflow.md)

The stock BIM workflow covers openings and independent walls, slabs, structural elements and trusses. It records additions, geometry revisions and removals. Extend the same rules to dependent assemblies and to the optional SketchArch integration for sketch-driven hosts.

Continue with active-phase highlighting and context-menu access. Run an early read-only SketchArch compatibility check in parallel. Add the optional toolbar and finish its icons after the lifecycle workflow passes its acceptance tests. Add phase completion and scenarios after the linear workflow is stable.

## 1. Active phase and model tree

- [ ] Keep one active lifecycle phase per open document. Use FreeCAD's native active-object highlighting, including the configured active-container colour and bold text. Keep phase names as entered by the user. Test the highlighting on the existing phase groups in FreeCAD 26.3 before changing their view provider. [FreeCAD active-object conventions](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Std_Part.md#active-status)
- [ ] Single-click selects a phase and shows its properties. Double-click and **Activate Phase** switch the active phase. Activating the same phase again keeps it active. Inactive phase branches remain expandable and selectable.
- [ ] Enable **Set Active Phase…** as soon as the document has a named phase. Include empty phases and **Original**. Show **Phase: Original** in the phase selector when the original state is active. Keep original BIM objects in their existing tree locations.
- [ ] Use the active phase for the 3D end state and as the proposed target of new lifecycle work. Keep the eye icon responsible for ordinary 3D visibility. Opening a summary for a different phase leaves the active 3D phase in place.
- [ ] Show the work recorded in each phase under that phase. Keep a single tree location for each generated wall, window and opening change. Carry unchanged geometry forward in 3D through its earlier state without repeating its row in every phase. Keep demolition and infill geometry under the affected object.
- [ ] Keep TechDraw views, phase summaries and IFC exports tied to their explicit source phase. Reopening a document should restore a valid display phase or fall back to **Original**. Confirm that switching phases preserves drawing sources and model history.
- [ ] Give drawing sources an explicit presentation as well as a phase. Start with **Before**, **Changes** and **Completed**. Verify a manually created TechDraw change view that follows model updates while keeping its source phase and presentation when the 3D phase changes.

## 2. Menus and command behaviour

Use **BIM → Manage → Lifecycle** as the main entry point. Add a **Lifecycle** submenu to the model tree context menu when the clicked object has applicable actions. Bind menu, context and toolbar entries to the same commands and validation rules. Verify that right-click acts on the clicked row even when another row was previously selected. Add 3D context actions once a selected face or edge can reliably identify the intended lifecycle object. [FreeCAD workbench manipulators](https://www.freecad.org/dev/academy/guides/manipulators/)

| Command | Context menu target | Behaviour |
| --- | --- | --- |
| **Create Phase…** | Lifecycle root | Enter a name, optional date or year, and description. Keep the new phase available even when it contains no changes. |
| **Set Active Phase…** / **Activate Phase** | Inactive phase row | The Manage command opens the phase selector. The context command activates the clicked phase directly. |
| **Phase Properties…** | Phase row | Edit the name, date and description. Dates describe the schedule, and the explicit lifecycle order controls evaluation. |
| **Delete Phase…** | Phase row | Show the affected versions, drawings and dependent later phases before confirming. Recompute surviving states. If the active phase is deleted, activate the nearest preceding phase or **Original**. |
| **Add Opening in Phase…** | Supported wall | Create an empty BIM opening in the wall version for the selected phase. Enter dimensions and wall-relative offsets. |
| **Fit Window in Phase…** | Empty lifecycle opening | Select the aperture from its current or earlier phase. The Manage command prepares the target wall version when needed and installs a native fixed window in the existing cut. |
| **Add Elements in Phase…** | Newly modelled BIM elements | Record the phase in which the selected elements first exist. |
| **Change Element in Phase…** | Current element and an independently modelled revision | Continue the same element history with the revised geometry. |
| **Remove Elements in Phase…** | Current BIM elements | End the selected element lifetimes while preserving the previous states. |
| **Create Window Version…** | Supported existing window | Create or select the editable version in the target phase. Change dimensions and other supported properties in the native **Data** panel. |
| **Remove Window in Phase…** | Window present in the preceding wall state | Schedule removal of a wall-cutting or fitted window and choose **Keep Opening** or **Fill Opening**. |
| **Fill Opening in Phase…** | Opening present in the preceding wall state | Close the opening, remove any inherited filling and record the wall material added. |
| **Move Wall in All Phases…** | Versioned wall | Show the affected phases and apply the requested translation to the wall versions and their hosted windows in one Undo step. |
| **Phase Summary…** | Phase row | Open quantities for the selected phase. Link each quantity row to its source object. The toolbar entry opens the active phase. |
| **Show Phase Changes** | Changed window, opening or comparison row | Show the corresponding demolition and infill geometry. Offer to activate its phase if it differs from the current view. |
| **Export Wall Phase to IFC…** | Supported wall or its window | Ask which wall state to export. Single-wall snapshots cover empty openings, installed and removed windows, and closed openings. Extend the checks to multiple hosts. |

- [ ] Limit the first context-menu implementation to single-object modelling actions. Show only applicable commands in the context menu. Use the main menu's enabled state for commands that require a particular selection.
- [ ] Add **Phase Created** and **Phase Removed** under **Data → Lifecycle**. Link to phases by identity so renaming a phase preserves references. Property edits use the same validation as the commands. Existing models use **Original** for elements without creation information.
- [ ] Keep creation, removal and filling as explicit operations. Show the object, target phase and opening outcome before committing. A cancelled operation restores the previous state. Undo and Redo cover the object operation, host changes, and dependent comparisons together.
- [ ] Keep phase deletion separate from object removal. If deleting a phase would leave an unresolved dependency, explain it and link to the affected object. One example is deleting the phase that created an opening used by a later window.

## 3. Menu cleanup and toolbar

- [ ] Retire **Assign Objects to Phase…** from the main menu once the new creation and removal workflows are available. Preserve existing membership data and the command ID for older macros. Keep **Create Window Version…** as the visible entry point for editing an existing window in a phase.
- [ ] Preserve the existing command IDs for **Modify Opening**, **Compare wall phases** and the old **Opening Phase History** commands. They are already outside the Lifecycle menu. Keep **Create Change Drawing…** and **Reload Renovation Lab Code** available in development mode. Use standard TechDraw tools for production drawings.
- [ ] Add an optional **Lifecycle** toolbar inside BIM with a phase selector, **Create Phase…**, **Phase Summary…** and **Show Phase Changes**. Show the active phase name even when an unrelated object is selected. Keep phase deletion and object removal in menus where the target is explicit.
- [ ] Design toolbar icons after the commands and labels are stable. Use text or tooltips with the icons and check light and dark themes. Use FreeCAD's native highlighting for active phase rows.

## 4. Creation, removal and later corrections

- [ ] Track the window and its opening separately. Each active opening is responsible for one cut in its host. The filling window refers to the opening. When adopting an existing hosted BIM window, preserve its original cut as part of the baseline and verify that fitting, replacing or removing the window applies the cut only once.
- [ ] Resolve the wall state from openings that exist in the requested phase. Record window installation and removal as object work even when wall quantities are zero. Count shared wall material once and link each quantity to the affected object.
- [ ] Treat a correction to an earlier state, an edit to the same element in a later phase and a physical replacement as distinct operations. Recompute inherited geometry and quantities after a correction. Preserve later explicit edits and check dependencies before removing or moving an event. A replacement ends the previous element's lifetime and starts a new element's lifetime while retaining the existing opening when appropriate.
- [x] Verify that an opening keeps its identity when a later phase fits a window. The IFC4.3 snapshot adds a fill relationship, and subsequent snapshots retain the window identity.
- [x] Verify IFC4.3 snapshots after removing a fitted window. Check both the retained-aperture and wall-infill outcomes.
- [x] Verify partition relocation, wall and slab extensions, addition of native trusses and like-for-like floor replacement.
- [ ] Extend element histories to joined or hosted assemblies. Define the mapping of element lifetimes and version identities in multi-element IFC export.

## 5. Optional SketchArch integration

- [ ] Keep Renovation Lab's installation, startup, menus, native model operations and stock BIM regression suite independent of SketchArch. Use a separate geometry integration that is loaded only when a selected source needs it. Keep phase selection, lifecycle records, quantity reporting and the user-facing commands shared.
- [ ] Check the selected host, its source sketch and the available SketchArch capabilities before enabling SketchArch-specific actions. Use the same checks from Manage, the model tree and the toolbar. Preserve the stock BIM path for supported native objects in mixed documents.
- [ ] When a model references SketchArch and the integration is unavailable or incompatible, explain which objects require it and which tasks remain available. Let FreeCAD display whatever saved geometry it can restore. Preserve the source links, variants and lifecycle data. Block operations that would recalculate or replace affected geometry without its dependencies.
- [ ] Start by inspecting a saved existing and proposed wall pair. Map matching walls explicitly and identify new walls separately. Record the FreeCAD and SketchArch versions used in the test. Verify live recompute before offering phase editing for sketch-driven hosts.
- [ ] Preserve the shared layout sketch, each wall's selected edges and **Variant PropertySet**, and the attachment references of windows and doors. Check T-joints and dependent elements on both sides of a phase transition. Test a reordered sketch segment and a removed segment. Preserve the attachment when its identity is still resolvable and report the affected object when it is missing or ambiguous. [SketchArch features and edge references](https://github.com/paullee0/FreeCAD_SketchArch#ii-features)
- [ ] Treat cuts through several host objects as a separate modelling and exchange case. Attribute each cut to its host in the selected phase and count a shared filling once. For IFC4.3, map openings to their respective elements and choose the fill relationship for the physical window or door. Test the geometry and relationships after Native IFC reimport before enabling export for this case. [IFC opening and host](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC fill relationship](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcElement.htm)

## 6. Acceptance tests

### Lifecycle workflow

| Phase | Actions | Expected result |
| --- | --- | --- |
| **1950 · Original building** | Model original walls, openings and windows. | The original building state is available throughout the test. |
| **1980 · Window renovation** | Resize existing windows, remove one window and fill its old opening, and create empty opening A. | Earlier window dimensions remain in the original state. The old opening is filled and A is open. |
| **2000 · Major renovation** | Fit a window in opening A and create empty opening B. Test both orders with an initially empty target phase. | Both actions share the same target wall version. B accounts for wall demolition. A retains its original cut and records one installation. |
| **2005 · Window removal** | Remove the window from A. Test **Keep Opening** and **Fill Opening** separately. | **Keep Opening** leaves A and B open and reports one removed window and zero wall demolition or infill. **Fill Opening** records the infill of A and preserves B. |

### Regression and interface checks

- [ ] Switch phases from the model tree, context menu and toolbar. Check active highlighting, ordinary selection and 3D visibility independently. Open two documents and check that each retains its own active phase.
- [ ] Open a phase summary and TechDraw drawing for an inactive phase. Switch the 3D phase and verify that both still reference their own sources.
- [ ] Exercise confirmation, Cancel, Undo, Redo, phase renaming, phase deletion and reopening a saved file. Test deleting the active phase and trying to delete the earlier phase that created opening A.
- [ ] Add a new 1,200 × 1,000 mm through-opening to a 200 mm wall and check **0.240 m³** of demolition. Fill a 1,000 × 1,000 mm opening in the same wall and check **0.200 m³** of infill. Test multiple operations on one host and reconcile the totals with its wall solids.
- [ ] Replace a window in an unchanged opening. Check one removal, one installation and zero wall demolition or infill. Verify that the opening keeps its identity and the replacement window has its own identity.
- [ ] Run the stock BIM acceptance tests in a clean FreeCAD profile without SketchArch. Use a separate profile with a supported SketchArch version for its compatibility tests. Check a mixed document and reopen a SketchArch-dependent working copy without the add-on to verify safe handling and recovery of its data.
- [ ] Use the existing [regression runner](lifecycle-workflow.md#run-the-regression-checks) for geometry, quantities and IFC. Verify menu selection, highlighting and command behaviour in the FreeCAD 26.3 GUI.

## 7. Planned and completed work, then scenarios

- [ ] Add explicit **Planned** and **Completed** states after the linear workflow is stable. A phase of either kind can be active. Let the user record completion and keep it independent of the displayed phase and effective date.
- [ ] Add scenarios that branch from an explicitly chosen phase and inherit the same earlier state. Store each branch's changes independently. Test **Keep opening A** and **Fill opening A** as parallel alternatives from the 2000 phase, each with its own quantities and drawing sources.
- [ ] Extend the object lifecycle model to doors and other BIM elements after the window and opening acceptance case passes.
- [ ] Add material-specific infill and layer-by-layer quantities after the single-layer case passes. Check an equal-volume material replacement as a work item even when the wall solid stays the same.
