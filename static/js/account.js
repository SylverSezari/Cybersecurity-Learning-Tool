// Admin page state mirrors the loaded catalog until changes are explicitly saved.
const accessToken = sessionStorage.getItem("access_token");
const activeList = document.getElementById("activeChapters");
const inactiveList = document.getElementById("inactiveChapters");
const statusMessage = document.getElementById("chapterStatus");
const saveButton = document.getElementById("saveChanges");
const saveHint = document.getElementById("saveHint");
const updateSelect = document.getElementById("updateChapterSelect");
const deleteSelect = document.getElementById("deleteChapterSelect");
const exerciseChapterSelect = document.getElementById("exerciseChapterSelect");
const updateExerciseSelect = document.getElementById("updateExerciseSelect");
const deleteExerciseSelect = document.getElementById("deleteExerciseSelect");
const exerciseStatus = document.getElementById("exerciseStatus");
const accountStatus = document.getElementById("accountsStatus");
const challengeStatus = document.getElementById("challengeStatus");
const updateAccountSelect = document.getElementById("updateAccountSelect");
const deleteAccountSelect = document.getElementById("deleteAccountSelect");
const deleteAccountsByKlasseSelect = document.getElementById("deleteAccountsByKlasseSelect");
const resetLeaderboardKlasseSelect = document.getElementById("resetLeaderboardKlasse");
const updateChallengeSelect = document.getElementById("updateChallengeSelect");
const deleteChallengeSelect = document.getElementById("deleteChallengeSelect");
const activeChallengeList = document.getElementById("activeChallenges");
const inactiveChallengeList = document.getElementById("inactiveChallenges");
const saveChallengeChanges = document.getElementById("saveChallengeChanges");
const challengeOrderHint = document.getElementById("challengeOrderHint");
let chapters = [];
let exercises = [];
let challenges = [];
let savedExerciseOrders = new Map();
let exerciseOrderDrafts = new Map();
let accounts = [];
let savedOrder = "[]";
let savedChallengeOrder = "[]";
const apiErrorMessages = new Map([
	["Invalid account", "Ungültiges Benutzerkonto."],
	["Account no longer exists", "Dieses Benutzerkonto existiert nicht mehr."],
	["Chapter not found", "Kapitel nicht gefunden."],
	["Exercise not found", "Übung nicht gefunden."],
	["Exercise is locked", "Diese Übung ist noch gesperrt."],
	["Exercise file not found", "Übungsdatei nicht gefunden."],
	["Account not found", "Benutzerkonto nicht gefunden."],
	["Account with this username exists already", "Ein Benutzerkonto mit diesem Benutzernamen existiert bereits."],
	["Account with this username already exists", "Ein Benutzerkonto mit diesem Benutzernamen existiert bereits."],
	["Invalid username or password", "Benutzername oder Passwort ist falsch."],
	["Chapter with this title exists already", "Ein Kapitel mit diesem Titel existiert bereits."],
	["Chapter with this title already exists", "Ein Kapitel mit diesem Titel existiert bereits."],
	["Assigned chapter positions must be unique", "Die Reihenfolge der Kapitel darf keine doppelten Positionen enthalten."],
	["Include each existing chapter exactly once", "Jedes vorhandene Kapitel muss genau einmal enthalten sein."],
	["Exercise with this title already created", "Eine Übung mit diesem Titel existiert bereits."],
	["Exercise with this filename already created", "Eine Übung mit diesem Dateinamen existiert bereits."],
	["Challenge not found", "Challenge nicht gefunden."],
	["Invalid leaderboard class", "Ungültige Klasse für die Bestenliste."],
	["A class is required", "Bitte wähle eine Klasse aus."],
	["Challenge with this title already exists", "Eine Challenge mit diesem Titel existiert bereits."],
	["Challenge with this filename already exists", "Eine Challenge mit diesem Dateinamen existiert bereits."],
	["Challenge file has no registered randomizer", "Für diese Challenge-Datei ist kein Zufallsgenerator registriert."],
	["Include each challenge exactly once", "Jede Challenge muss genau einmal in der Reihenfolge enthalten sein."],
	["Position already assigned", "Diese Position ist bereits vergeben."],
	["Include each assigned exercise exactly once", "Jede zugewiesene Übung muss genau einmal enthalten sein."],
	["User account required", "Ein Benutzerkonto ist erforderlich."],
	["Invalid or expired authentication token", "Die Sitzung ist ungültig oder abgelaufen."],
	["Admin privileges required", "Administratorrechte erforderlich."],
]);

// Keep solution values typed so the API receives booleans and numbers as JSON scalars.
function createSolutionRow(value = "") {
	const row = document.createElement("div");
	row.className = "solution-row";
	const typeSelect = document.createElement("select");
	typeSelect.className = "solution-type";
	typeSelect.setAttribute("aria-label", "Lösungstyp");
	for (const [label, type] of [["Text", "text"], ["Zahl", "number"], ["Wahrheitswert", "boolean"]]) {
		typeSelect.add(new Option(label, type));
	}
	const valueType = typeof value === "boolean" ? "boolean" : typeof value === "number" ? "number" : "text";
	typeSelect.value = valueType;
	let valueControl = createSolutionValueControl(valueType, value);
	const removeButton = document.createElement("button");
	removeButton.className = "action-button danger-action solution-remove-button";
	removeButton.type = "button";
	removeButton.textContent = "Entfernen";
	removeButton.setAttribute("aria-label", "Lösung entfernen");
	removeButton.addEventListener("click", () => row.remove());
	typeSelect.addEventListener("change", () => {
		const replacement = createSolutionValueControl(typeSelect.value);
		row.replaceChild(replacement, valueControl);
		valueControl = replacement;
	});
	row.append(typeSelect, valueControl, removeButton);
	return row;
}

// Render each solution with an input that preserves the value's intended JSON type.
function createSolutionValueControl(type, value = "") {
	if (type === "boolean") {
		const select = document.createElement("select");
		select.className = "solution-value";
		select.setAttribute("aria-label", "Wahrheitswert");
		select.add(new Option("Wahr", "true"));
		select.add(new Option("Falsch", "false"));
		select.value = String(value === true);
		return select;
	}
	const input = document.createElement("input");
	input.className = "solution-value";
	input.type = type === "number" ? "number" : "text";
	input.setAttribute("aria-label", type === "number" ? "Zahlenlösung" : "Textlösung");
	if (type === "number") input.step = "any";
	input.value = value === "" ? "" : String(value);
	input.required = true;
	return input;
}

function setSolutionRows(containerId, solutions = []) {
	const container = document.getElementById(containerId);
	container.replaceChildren(...solutions.map((solution) => createSolutionRow(solution)));
}

function readSolutions(containerId) {
	// An undefined result signals invalid input; an empty array means no tasks.
	const solutions = [];
	for (const row of document.getElementById(containerId).querySelectorAll(".solution-row")) {
		const type = row.querySelector(".solution-type").value;
		const control = row.querySelector(".solution-value");
		if (type === "boolean") {
			solutions.push(control.value === "true");
			continue;
		}
		if (!control.value.trim() || !control.reportValidity()) return undefined;
		solutions.push(type === "number" ? control.valueAsNumber : control.value);
	}
	return solutions;
}

document.querySelectorAll("[data-add-solution]").forEach((button) => {
	button.addEventListener("click", () => {
		const containerId = button.dataset.addSolution;
		const row = createSolutionRow();
		document.getElementById(containerId).append(row);
		row.querySelector(".solution-value").focus();
	});
});

function setStatus(message) {
	if (statusMessage) statusMessage.textContent = message;
	if (exerciseStatus) exerciseStatus.textContent = message;
	if (accountStatus) accountStatus.textContent = message;
	if (challengeStatus) challengeStatus.textContent = message;
}

// Chapter activation and ordering are edited locally, then saved as one validated snapshot.
function chapterOrder() {
	// Serialize only persisted ordering fields to detect unsaved edits reliably.
	return JSON.stringify(chapters.map(({ id, active, position }) => ({ id, active, position })));
}

function updateDirtyState() {
	const dirty = chapterOrder() !== savedOrder;
	saveButton.disabled = !dirty;
	saveHint.textContent = dirty
		? "Reihenfolge oder Sichtbarkeit geändert. Speichere, um die Änderungen zu übernehmen."
		: "Änderungen an Reihenfolge und Sichtbarkeit sind noch nicht gespeichert.";
}

function sortedChapters() {
	// Active chapters use their saved position; inactive chapters stay in stable ID order.
	return [...chapters].sort((first, second) => {
		if (first.active !== second.active) return first.active ? -1 : 1;
		if (first.active) return first.position - second.position || first.id - second.id;
		return first.id - second.id;
	});
}

function reorderDraft() {
	// Rebuild the draft positions from the rendered lists after a drag or button move.
	const activeIds = [...activeList.children].map((row) => Number(row.dataset.chapterId));
	const inactiveIds = [...inactiveList.children].map((row) => Number(row.dataset.chapterId));
	const byId = new Map(chapters.map((chapter) => [chapter.id, chapter]));
	chapters = [
		...activeIds.map((id, position) => ({ ...byId.get(id), active: true, position })),
		...inactiveIds.map((id) => ({ ...byId.get(id), active: false, position: -1 })),
	];
	updateDirtyState();
}

function moveChapter(row, offset) {
	// Move by one position within the current active or inactive list only.
	const list = row.parentElement;
	const target = list.children[[...list.children].indexOf(row) + offset];
	if (!target) return;
	if (offset < 0) list.insertBefore(row, target);
	else list.insertBefore(target, row);
	reorderDraft();
	row.querySelector("button")?.focus();
}

function makeChapterRow(chapter, list) {
	// Bind keyboard controls, drag-and-drop, and activation to a single list item.
	const row = document.createElement("li");
	row.className = "chapter-row";
	row.draggable = chapter.active;
	row.dataset.chapterId = chapter.id;
	row.innerHTML = `
		<span class="chapter-row-title"></span>
		<label class="chapter-toggle">
			<input type="checkbox" aria-label="Kapitel aktivieren" ${chapter.active ? "checked" : ""} />
			<span>Aktiv</span>
		</label>
		<div class="chapter-order-controls">
			<button class="move-button" type="button" aria-label="Kapitel nach oben verschieben" title="Nach oben">&#8593;</button>
			<button class="move-button" type="button" aria-label="Kapitel nach unten verschieben" title="Nach unten">&#8595;</button>
			<span class="drag-grip" aria-hidden="true">&#8942;</span>
		</div>`;
	row.querySelector(".chapter-row-title").textContent = chapter.title;
	row.querySelector("input").addEventListener("change", (event) => {
		chapter.active = event.target.checked;
		renderChapters();
		updateDirtyState();
	});
	const [moveUp, moveDown] = row.querySelectorAll(".move-button");
	moveUp.disabled = !chapter.active;
	moveDown.disabled = !chapter.active;
	moveUp.addEventListener("click", () => moveChapter(row, -1));
	moveDown.addEventListener("click", () => moveChapter(row, 1));
	row.addEventListener("dragstart", (event) => {
		row.classList.add("is-dragging");
		event.dataTransfer.setData("text/plain", String(chapter.id));
		event.dataTransfer.effectAllowed = "move";
	});
	row.addEventListener("dragend", () => row.classList.remove("is-dragging"));
	row.addEventListener("dragover", (event) => {
		event.preventDefault();
		event.dataTransfer.dropEffect = "move";
	});
	row.addEventListener("drop", (event) => {
		event.preventDefault();
		const draggedId = Number(event.dataTransfer.getData("text/plain"));
		const draggedRow = document.querySelector(`[data-chapter-id="${draggedId}"]`);
		if (!draggedRow || draggedRow === row || draggedRow.parentElement !== list) return;
		const bounds = row.getBoundingClientRect();
		const insertAfter = event.clientY > bounds.top + bounds.height / 2;
		list.insertBefore(draggedRow, insertAfter ? row.nextSibling : row);
		reorderDraft();
	});
	return row;
}

function updateChapterOptions() {
	for (const select of [updateSelect, deleteSelect]) {
		const selectedId = select.value;
		select.replaceChildren(new Option("Kapitel auswählen", ""));
		for (const chapter of sortedChapters()) {
			select.add(new Option(chapter.title, String(chapter.id)));
		}
		if (chapters.some((chapter) => String(chapter.id) === selectedId)) {
			select.value = selectedId;
		}
		select.disabled = chapters.length === 0;
	}
	const selectedChapter = chapters.find((chapter) => String(chapter.id) === updateSelect.value);
	if (selectedChapter) {
		document.getElementById("updateChapterTitle").value = selectedChapter.title;
		document.getElementById("updateChapterPicture").value = selectedChapter.picture || "";
	}
		updateExerciseChapterOptions();
		renderExerciseLists();
}

function renderChapters() {
	// Recreate both lists from the current draft and refresh dependent selectors.
	activeList.replaceChildren();
	inactiveList.replaceChildren();
	const ordered = sortedChapters();
	const activeChapters = ordered.filter((chapter) => chapter.active);
	const inactiveChapters = ordered.filter((chapter) => !chapter.active);
	activeChapters.forEach((chapter) => activeList.append(makeChapterRow(chapter, activeList)));
	inactiveChapters.forEach((chapter) => inactiveList.append(makeChapterRow(chapter, inactiveList)));
	document.getElementById("activeCount").textContent = `Aktiv: ${activeChapters.length}`;
	document.getElementById("inactiveCount").textContent = `Inaktiv: ${inactiveChapters.length}`;
	document.getElementById("activeEmpty").hidden = activeChapters.length > 0;
	document.getElementById("inactiveEmpty").hidden = inactiveChapters.length > 0;
	updateChapterOptions();
}

async function apiRequest(path, options = {}) {
	// Centralize bearer authentication, JSON headers, and user-facing API errors.
	const response = await fetch(window.appUrl(path), {
		...options,
		headers: {
			Authorization: `Bearer ${accessToken}`,
			...(options.body ? { "Content-Type": "application/json" } : {}),
			...options.headers,
		},
	});
	if (!response.ok) {
		const body = await response.json().catch(() => ({}));
		const message = typeof body.detail === "string"
			? apiErrorMessages.get(body.detail)
			: null;
		throw new Error(message || "Die Anfrage konnte nicht abgeschlossen werden.");
	}
	return response.status === 204 ? null : response.json();
}

async function loadChapters() {
	chapters = await apiRequest("/api/chapters");
	chapters = sortedChapters();
	savedOrder = chapterOrder();
	renderChapters();
	updateDirtyState();
	setStatus(`${chapters.length} Kapitel geladen`);
}

function showError(error) {
	setStatus(error.message);
}

// Exercise assignment and editing use the currently selected chapter as their context.
function updateExerciseChapterOptions() {
	const selectedId = exerciseChapterSelect.value;
	exerciseChapterSelect.replaceChildren(new Option("Kapitel auswählen", ""));
	for (const chapter of sortedChapters()) {
		exerciseChapterSelect.add(new Option(chapter.title, String(chapter.id)));
	}
	if (chapters.some((chapter) => String(chapter.id) === selectedId)) {
		exerciseChapterSelect.value = selectedId;
	} else if (chapters.length > 0) {
		exerciseChapterSelect.value = String(sortedChapters()[0].id);
	}
	exerciseChapterSelect.disabled = chapters.length === 0;
}

function makeExerciseRow(exercise, actionLabel, action) {
	const row = document.createElement("li");
	row.className = "exercise-row";
	const details = document.createElement("div");
	details.className = "exercise-row-details";
	const title = document.createElement("span");
	title.className = "exercise-row-title";
	title.textContent = exercise.title;
	const filename = document.createElement("span");
	filename.className = "exercise-row-filename";
	filename.textContent = exercise.html_filename;
	details.append(title, filename);
	row.append(details);
	if (actionLabel === "Zuweisung aufheben") {
		row.draggable = true;
		row.dataset.exerciseId = String(exercise.id);
		const controls = document.createElement("div");
		controls.className = "exercise-order-controls";
		controls.innerHTML = `
			<button class="move-button" type="button" aria-label="Übung nach oben verschieben" title="Nach oben">&#8593;</button>
			<button class="move-button" type="button" aria-label="Übung nach unten verschieben" title="Nach unten">&#8595;</button>
			<span class="drag-grip" aria-hidden="true">&#8942;</span>`;
		const [moveUp, moveDown] = controls.querySelectorAll(".move-button");
		const rowIndex = [...row.parentElement?.children || []].length;
		moveUp.disabled = rowIndex === 0;
		moveDown.disabled = false;
		moveUp.addEventListener("click", () => moveExercise(row, -1));
		moveDown.addEventListener("click", () => moveExercise(row, 1));
		row.addEventListener("dragstart", (event) => {
			row.classList.add("is-dragging");
			event.dataTransfer.setData("text/plain", String(exercise.id));
			event.dataTransfer.effectAllowed = "move";
		});
		row.addEventListener("dragend", () => row.classList.remove("is-dragging"));
		row.addEventListener("dragover", (event) => {
			event.preventDefault();
			event.dataTransfer.dropEffect = "move";
		});
		row.addEventListener("drop", (event) => {
			event.preventDefault();
			const draggedId = Number(event.dataTransfer.getData("text/plain"));
			const draggedRow = [...row.parentElement.children].find(
				(item) => Number(item.dataset.exerciseId) === draggedId,
			);
			if (!draggedRow || draggedRow === row) return;
			const bounds = row.getBoundingClientRect();
			const insertAfter = event.clientY > bounds.top + bounds.height / 2;
			row.parentElement.insertBefore(draggedRow, insertAfter ? row.nextSibling : row);
			captureExerciseOrderDraft(Number(exerciseChapterSelect.value));
			renderExerciseLists();
		});
		row.append(controls);
	}
	if (actionLabel) {
		const button = document.createElement("button");
		button.className = "exercise-row-action";
		button.type = "button";
		button.textContent = actionLabel;
		button.addEventListener("click", action);
		row.append(button);
	}
	return row;
}

function moveExercise(row, offset) {
	const list = row.parentElement;
	const target = list.children[[...list.children].indexOf(row) + offset];
	if (!target) return;
	if (offset < 0) list.insertBefore(row, target);
	else list.insertBefore(target, row);
	captureExerciseOrderDraft(Number(exerciseChapterSelect.value));
	renderExerciseLists();
	document.querySelector(`[data-exercise-id="${row.dataset.exerciseId}"] .move-button`).focus();
}

function captureExerciseOrderDraft(chapterId) {
	exerciseOrderDrafts.set(
		chapterId,
		[...document.getElementById("assignedExercises").children]
			.map((row) => Number(row.dataset.exerciseId)),
	);
	updateExerciseOrderDirtyState();
}

function updateExerciseOrderDirtyState() {
	const chapterId = Number(exerciseChapterSelect.value);
	const draft = exerciseOrderDrafts.get(chapterId) || [];
	const saved = savedExerciseOrders.get(chapterId) || [];
	const dirty = draft.length === saved.length && draft.some((id, index) => id !== saved[index]);
	const saveExerciseOrder = document.getElementById("saveExerciseOrder");
	const hint = document.getElementById("exerciseOrderHint");
	saveExerciseOrder.disabled = !chapterId || !dirty;
	hint.textContent = dirty
		? "Reihenfolge geändert. Speichere, um die Änderungen zu übernehmen."
		: "Änderungen an der Übungsreihenfolge sind noch nicht gespeichert.";
}

function renderExerciseLists() {
	// Show selected-chapter assignments alongside the complete exercise catalog.
	if (!exerciseChapterSelect) return;
	const chapterId = Number(exerciseChapterSelect.value);
	const assigned = exercises
		.filter((exercise) => exercise.chapter_id === chapterId)
		.sort((first, second) => (first.position ?? 0) - (second.position ?? 0));
	const assignedById = new Map(assigned.map((exercise) => [exercise.id, exercise]));
	const draftOrder = exerciseOrderDrafts.get(chapterId) || assigned.map((exercise) => exercise.id);
	assigned.splice(0, assigned.length, ...draftOrder.map((id) => assignedById.get(id)).filter(Boolean));
	const unassigned = exercises.filter(
		(exercise) => exercise.chapter_id === -1 || exercise.chapter_id === null,
	);
	const assignedList = document.getElementById("assignedExercises");
	const unassignedList = document.getElementById("unassignedExercises");
	assignedList.replaceChildren();
	unassignedList.replaceChildren();
	for (const [index, exercise] of assigned.entries()) {
		const row = makeExerciseRow(
			exercise,
			"Zuweisung aufheben",
			() => assignExercise(exercise.id, -1),
		);
		const controls = row.querySelectorAll(".move-button");
		controls[0].disabled = index === 0;
		controls[1].disabled = index === assigned.length - 1;
		assignedList.append(row);
	}
	for (const exercise of unassigned) {
		unassignedList.append(makeExerciseRow(exercise, "Zuweisen", () => assignExercise(exercise.id, chapterId)));
	}
	document.getElementById("assignedCount").textContent = String(assigned.length);
	document.getElementById("unassignedCount").textContent = String(unassigned.length);
	document.getElementById("assignedEmpty").hidden = assigned.length > 0 || !chapterId;
	document.getElementById("unassignedEmpty").hidden = unassigned.length > 0;
	updateExerciseOrderDirtyState();
	const allExercises = document.getElementById("allExercises");
	allExercises.replaceChildren();
	for (const exercise of [...exercises].sort((first, second) => first.title.localeCompare(second.title))) {
		const item = document.createElement("li");
		const title = document.createElement("span");
		title.className = "catalog-title";
		title.textContent = exercise.title;
		const metadata = document.createElement("span");
		metadata.className = "catalog-metadata";
		const chapter = chapters.find((item) => item.id === exercise.chapter_id);
		metadata.textContent = [
			chapter ? chapter.title : "Nicht zugewiesen",
			exercise.requires_previous ? "Vorherige Übung erforderlich" : "",
		].filter(Boolean).join(" · ");
		item.append(title, metadata);
		allExercises.append(item);
	}
	document.getElementById("allExercisesEmpty").hidden = exercises.length > 0;
	updateExerciseOptions();
}

function updateExerciseOptions() {
	for (const select of [updateExerciseSelect, deleteExerciseSelect]) {
		const selectedId = select.value;
		select.replaceChildren(new Option("Übung auswählen", ""));
		for (const exercise of [...exercises].sort((first, second) => first.title.localeCompare(second.title))) {
			select.add(new Option(exercise.title, String(exercise.id)));
		}
		if (exercises.some((exercise) => String(exercise.id) === selectedId)) {
			select.value = selectedId;
		}
		select.disabled = exercises.length === 0;
	}
	fillExerciseUpdateForm();
}

function fillExerciseUpdateForm() {
	// Keep the editor synchronized with the selected catalog entry.
	const exercise = exercises.find((item) => String(item.id) === updateExerciseSelect.value);
	if (!exercise) return;
	document.getElementById("updateExerciseTitle").value = exercise.title;
	document.getElementById("updateExerciseFilename").value = exercise.html_filename;
	setSolutionRows("updateExerciseSolutions", exercise.solution || []);
	document.getElementById("updateExerciseRequiresPrevious").checked = exercise.requires_previous;
}

async function loadExercises() {
	exercises = await apiRequest("/api/exercises");
	const chapterIds = new Set([
		...chapters.map((chapter) => chapter.id),
		...exercises.map((exercise) => exercise.chapter_id).filter((id) => id > 0),
	]);
	const nextSavedOrders = new Map();
	const nextDrafts = new Map();
	for (const chapterId of chapterIds) {
		const persisted = exercises
			.filter((exercise) => exercise.chapter_id === chapterId)
			.sort((first, second) => (first.position ?? 0) - (second.position ?? 0))
			.map((exercise) => exercise.id);
		const previousDraft = exerciseOrderDrafts.get(chapterId) || persisted;
		const persistedIds = new Set(persisted);
		const draft = previousDraft.filter((id) => persistedIds.has(id));
		draft.push(...persisted.filter((id) => !draft.includes(id)));
		nextSavedOrders.set(chapterId, persisted);
		nextDrafts.set(chapterId, draft);
	}
	savedExerciseOrders = nextSavedOrders;
	exerciseOrderDrafts = nextDrafts;
	renderExerciseLists();
}

async function saveExerciseOrder() {
	const chapterId = Number(exerciseChapterSelect.value);
	const exerciseIds = exerciseOrderDrafts.get(chapterId) || [];
	if (!chapterId) return;
	try {
		await apiRequest(`/api/exercises/assignment/order/${chapterId}`, {
			method: "PUT",
			body: JSON.stringify({ exercise_ids: exerciseIds }),
		});
		await loadExercises();
		setStatus("Übungsreihenfolge gespeichert");
	} catch (error) {
		showError(error);
	}
}

async function assignExercise(exerciseId, chapterId) {
	// Choose the first free nonnegative position before asking the API to assign it.
	let position = -1;
	if (chapterId !== -1) {
		const occupied = new Set(
			exercises
				.filter((exercise) => exercise.chapter_id === chapterId)
				.map((exercise) => exercise.position),
		);
		position = 0;
		while (occupied.has(position)) position += 1;
	}
	try {
		await apiRequest(`/api/exercises/assignment?exercise_id=${exerciseId}`, {
			method: "PUT",
			body: JSON.stringify({ chapter_id: chapterId, position }),
		});
		await loadExercises();
		setStatus(chapterId === -1 ? "Übungszuweisung aufgehoben" : "Übung dem Kapitel zugewiesen");
	} catch (error) {
		showError(error);
	}
}

// Account catalog and its create, update, and delete selectors.
function updateAccountOptions() {
	for (const select of [updateAccountSelect, deleteAccountSelect]) {
		const selectedId = select.value;
		select.replaceChildren(new Option("Benutzerkonto auswählen", ""));
		for (const account of accounts) {
			select.add(new Option(account.username, String(account.id)));
		}
		if (accounts.some((account) => String(account.id) === selectedId)) {
			select.value = selectedId;
		}
		select.disabled = accounts.length === 0;
	}
	const selectedKlasse = deleteAccountsByKlasseSelect.value;
	const classes = [...new Set(accounts.map((account) => account.klasse))]
		.filter((klasse) => klasse.trim())
		.sort((first, second) => first.localeCompare(second, "de"));
	deleteAccountsByKlasseSelect.replaceChildren(new Option("Klasse auswählen", ""));
	for (const klasse of classes) {
		deleteAccountsByKlasseSelect.add(new Option(klasse, klasse));
	}
	if (classes.includes(selectedKlasse)) {
		deleteAccountsByKlasseSelect.value = selectedKlasse;
	}
	deleteAccountsByKlasseSelect.disabled = classes.length === 0;
	const selectedLeaderboardKlasse = resetLeaderboardKlasseSelect.value;
	resetLeaderboardKlasseSelect.replaceChildren(new Option("Alle Klassen", ""));
	for (const klasse of classes) {
		resetLeaderboardKlasseSelect.add(new Option(klasse, klasse));
	}
	if (classes.includes(selectedLeaderboardKlasse)) {
		resetLeaderboardKlasseSelect.value = selectedLeaderboardKlasse;
	}
	fillAccountUpdateForm();
}

function fillAccountUpdateForm() {
	const account = accounts.find((item) => String(item.id) === updateAccountSelect.value);
	if (!account) return;
	document.getElementById("updateAccountUsername").value = account.username;
	document.getElementById("updateAccountKlasse").value = account.klasse;
	document.getElementById("updateAccountPassword").value = "";
}

function renderAccounts() {
	const accountList = document.getElementById("accountList");
	accountList.replaceChildren();
	for (const account of accounts) {
		const item = document.createElement("li");
		const id = document.createElement("span");
		id.className = "account-list-id";
		id.textContent = String(account.id).padStart(3, "0");
		const username = document.createElement("span");
		username.className = "account-list-username";
		username.textContent = account.username;
		const klasse = document.createElement("span");
		klasse.className = "account-list-class";
		klasse.textContent = account.klasse;
		item.append(id, username, klasse);
		accountList.append(item);
	}
	document.getElementById("accountCount").textContent = `Benutzerkonten: ${accounts.length}`;
	document.getElementById("accountsEmpty").hidden = accounts.length > 0;
	updateAccountOptions();
}

async function loadAccounts() {
	accounts = await apiRequest("/api/accounts");
	accounts.sort((first, second) => first.username.localeCompare(second.username));
	renderAccounts();
	setStatus(`${accounts.length} Benutzerkonten geladen`);
}

function challengeOrder() {
	return JSON.stringify(challenges.map(({ id, active, position }) => ({ id, active, position })));
}

function updateChallengeDirtyState() {
	const dirty = challengeOrder() !== savedChallengeOrder;
	saveChallengeChanges.disabled = !dirty;
	challengeOrderHint.textContent = dirty
		? "Reihenfolge oder Sichtbarkeit geändert. Speichere, um die Änderungen zu übernehmen."
		: "Änderungen an Reihenfolge und Sichtbarkeit sind noch nicht gespeichert.";
}

function sortedChallenges() {
	return [...challenges].sort((first, second) => {
		if (first.active !== second.active) return first.active ? -1 : 1;
		if (first.active) return first.position - second.position || first.id - second.id;
		return first.id - second.id;
	});
}

function reorderChallengeDraft() {
	const activeIds = [...activeChallengeList.children].map((row) => Number(row.dataset.challengeId));
	const inactiveIds = [...inactiveChallengeList.children].map((row) => Number(row.dataset.challengeId));
	const byId = new Map(challenges.map((challenge) => [challenge.id, challenge]));
	const activeCount = activeIds.length;
	challenges = [...activeIds, ...inactiveIds].map((id, index) => {
		const challenge = byId.get(id);
		challenge.active = index < activeCount;
		challenge.position = challenge.active ? index : -1;
		return challenge;
	});
	updateChallengeDirtyState();
}

function moveChallengeRow(row, offset) {
	const list = row.parentElement;
	const target = list.children[[...list.children].indexOf(row) + offset];
	if (!target) return;
	if (offset < 0) list.insertBefore(row, target);
	else list.insertBefore(target, row);
	reorderChallengeDraft();
	row.querySelector("button")?.focus();
}

function makeChallengeRow(challenge, list) {
	const row = document.createElement("li");
	row.className = "chapter-row";
	row.draggable = challenge.active;
	row.dataset.challengeId = challenge.id;
	row.innerHTML = `
		<div>
			<span class="chapter-row-title"></span>
			<span class="catalog-metadata"></span>
		</div>
		<label class="chapter-toggle">
			<input type="checkbox" aria-label="Challenge aktivieren" ${challenge.active ? "checked" : ""} />
			<span>Aktiv</span>
		</label>
		<div class="chapter-order-controls">
			<button class="move-button" type="button" aria-label="Challenge nach oben verschieben" title="Nach oben">&#8593;</button>
			<button class="move-button" type="button" aria-label="Challenge nach unten verschieben" title="Nach unten">&#8595;</button>
			<span class="drag-grip" aria-hidden="true">&#8942;</span>
		</div>`;
	const challengeId = challenge.id;
	row.querySelector(".chapter-row-title").textContent = challenge.title;
	row.querySelector(".catalog-metadata").textContent = challenge.html_filename;
	row.querySelector("input").addEventListener("change", (event) => {
		const currentChallenge = challenges.find((item) => item.id === challengeId);
		if (!currentChallenge) {
			throw new Error(`Challenge ${challengeId} is no longer in the draft`);
		}
		currentChallenge.active = event.target.checked;
		renderChallengeOrder();
		reorderChallengeDraft();
	});
	const [moveUp, moveDown] = row.querySelectorAll(".move-button");
	moveUp.disabled = !challenge.active;
	moveDown.disabled = !challenge.active;
	moveUp.addEventListener("click", () => moveChallengeRow(row, -1));
	moveDown.addEventListener("click", () => moveChallengeRow(row, 1));
	row.addEventListener("dragstart", (event) => {
		row.classList.add("is-dragging");
		event.dataTransfer.setData("text/plain", String(challenge.id));
		event.dataTransfer.effectAllowed = "move";
	});
	row.addEventListener("dragend", () => row.classList.remove("is-dragging"));
	row.addEventListener("dragover", (event) => {
		event.preventDefault();
		event.dataTransfer.dropEffect = "move";
	});
	row.addEventListener("drop", (event) => {
		event.preventDefault();
		const draggedId = Number(event.dataTransfer.getData("text/plain"));
		const draggedRow = document.querySelector(`[data-challenge-id="${draggedId}"]`);
		if (!draggedRow || draggedRow === row || draggedRow.parentElement !== list) return;
		const bounds = row.getBoundingClientRect();
		const insertAfter = event.clientY > bounds.top + bounds.height / 2;
		list.insertBefore(draggedRow, insertAfter ? row.nextSibling : row);
		reorderChallengeDraft();
	});
	return row;
}

function renderChallengeOrder() {
	activeChallengeList.replaceChildren();
	inactiveChallengeList.replaceChildren();
	const ordered = sortedChallenges();
	const active = ordered.filter((challenge) => challenge.active);
	const inactive = ordered.filter((challenge) => !challenge.active);
	active.forEach((challenge) => activeChallengeList.append(makeChallengeRow(challenge, activeChallengeList)));
	inactive.forEach((challenge) => inactiveChallengeList.append(makeChallengeRow(challenge, inactiveChallengeList)));
	document.getElementById("activeChallengeCount").textContent = `Aktiv: ${active.length}`;
	document.getElementById("inactiveChallengeCount").textContent = `Inaktiv: ${inactive.length}`;
	document.getElementById("activeChallengesEmpty").hidden = active.length > 0;
	document.getElementById("inactiveChallengesEmpty").hidden = inactive.length > 0;
	updateChallengeDirtyState();
}

function updateChallengeOptions() {
	for (const select of [updateChallengeSelect, deleteChallengeSelect]) {
		const selectedId = select.value;
		select.replaceChildren(new Option("Challenge auswählen", ""));
		for (const challenge of challenges) {
			select.add(new Option(challenge.title, String(challenge.id)));
		}
		if (challenges.some((challenge) => String(challenge.id) === selectedId)) {
			select.value = selectedId;
		}
		select.disabled = challenges.length === 0;
	}
	fillChallengeUpdateForm();
}

function fillChallengeUpdateForm() {
	const challenge = challenges.find(
		(item) => String(item.id) === updateChallengeSelect.value,
	);
	if (!challenge) {
		document.getElementById("updateChallengeTitle").value = "";
		document.getElementById("updateChallengeFilename").value = "";
		return;
	}
	document.getElementById("updateChallengeTitle").value = challenge.title;
	document.getElementById("updateChallengeFilename").value = challenge.html_filename;
}

async function loadChallenges() {
	challenges = await apiRequest("/api/challenges");
	challenges = sortedChallenges();
	savedChallengeOrder = challengeOrder();
	renderChallengeOrder();
	updateChallengeOptions();
	setStatus(`${challenges.length} Challenges geladen`);
}

document.querySelectorAll(".admin-nav-button").forEach((button) => {
	button.addEventListener("click", () => {
		document.querySelectorAll(".admin-nav-button").forEach((item) => {
			item.classList.toggle("is-selected", item === button);
			if (item === button) item.setAttribute("aria-current", "page");
			else item.removeAttribute("aria-current");
		});
		for (const section of ["chapters", "exercises", "challenges", "accounts"]) {
			document.getElementById(`${section}Section`).hidden = button.dataset.section !== section;
		}
	});
});

// Chapter forms create, rename, and delete records; ordering changes are saved separately.
document.getElementById("addChapterForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const title = document.getElementById("newChapterTitle").value.trim();
	const picture = document.getElementById("newChapterPicture").value.trim();
	if (!title) return;
	try {
		await apiRequest("/api/chapters", {
			method: "POST",
			body: JSON.stringify({ title, picture: picture || null }),
		});
		event.target.reset();
		await loadChapters();
		statusMessage.textContent = "Kapitel hinzugefügt und deaktiviert";
	} catch (error) {
		showError(error);
	}
});

document.getElementById("updateChapterForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const chapterId = updateSelect.value;
	const title = document.getElementById("updateChapterTitle").value.trim();
	const picture = document.getElementById("updateChapterPicture").value.trim();
	if (!chapterId || !title) return;
	try {
		await apiRequest(`/api/chapters/update/${chapterId}`, {
			method: "PUT",
			body: JSON.stringify({ title, picture: picture || null }),
		});
		await loadChapters();
		statusMessage.textContent = "Kapiteltitel aktualisiert";
	} catch (error) {
		showError(error);
	}
});

document.getElementById("deleteChapterForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const chapterId = deleteSelect.value;
	const chapter = chapters.find((item) => String(item.id) === chapterId);
	if (!chapter || !window.confirm(`Möchtest du das Kapitel „${chapter.title}“ wirklich löschen?`)) return;
	try {
		await apiRequest(`/api/chapters/delete/${chapterId}`, { method: "DELETE" });
		await loadChapters();
		statusMessage.textContent = "Kapitel gelöscht";
	} catch (error) {
		showError(error);
	}
});

updateSelect.addEventListener("change", updateChapterOptions);
exerciseChapterSelect.addEventListener("change", renderExerciseLists);
document.getElementById("saveExerciseOrder").addEventListener("click", saveExerciseOrder);
updateExerciseSelect.addEventListener("change", fillExerciseUpdateForm);
updateChallengeSelect.addEventListener("change", fillChallengeUpdateForm);
updateAccountSelect.addEventListener("change", fillAccountUpdateForm);

// Challenge answer keys are generated per run from the registered challenge file.
document.getElementById("addChallengeForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const title = document.getElementById("newChallengeTitle").value.trim();
	const html_filename = document.getElementById("newChallengeFilename").value.trim();
	if (!title || !html_filename) return;
	try {
		await apiRequest("/api/challenges", {
			method: "POST",
			body: JSON.stringify({ title, html_filename }),
		});
		event.target.reset();
		await loadChallenges();
		setStatus("Challenge hinzugefügt und deaktiviert");
	} catch (error) {
		showError(error);
	}
});

// Keep an edited challenge's HTML reference and answer key in sync with its server record.
document.getElementById("updateChallengeForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const challengeId = updateChallengeSelect.value;
	const title = document.getElementById("updateChallengeTitle").value.trim();
	const html_filename = document.getElementById("updateChallengeFilename").value.trim();
	if (!challengeId || !title || !html_filename) return;
	try {
		await apiRequest(`/api/challenges/update/${challengeId}`, {
			method: "PUT",
			body: JSON.stringify({ title, html_filename }),
		});
		await loadChallenges();
		setStatus("Challenge aktualisiert");
	} catch (error) {
		showError(error);
	}
});

// Removing a challenge also clears any learner run that points at it on the server.
document.getElementById("deleteChallengeForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const challengeId = deleteChallengeSelect.value;
	const challenge = challenges.find((item) => String(item.id) === challengeId);
	if (!challenge || !window.confirm(`Möchtest du die Challenge „${challenge.title}“ löschen?`)) return;
	try {
		await apiRequest(`/api/challenges/delete/${challengeId}`, { method: "DELETE" });
		await loadChallenges();
		setStatus("Challenge gelöscht");
	} catch (error) {
		showError(error);
	}
});

document.getElementById("resetChallengeLeaderboardForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const klasse = resetLeaderboardKlasseSelect.value;
	const scope = klasse ? `der Klasse „${klasse}“` : "aller Klassen";
	if (!window.confirm(`Möchtest du die Challenge-Bestzeiten ${scope} zurücksetzen?`)) return;
	try {
		const query = klasse ? `?klasse=${encodeURIComponent(klasse)}` : "";
		const result = await apiRequest(`/api/challenges/leaderboard/reset${query}`, {
			method: "POST",
		});
		setStatus(`${result.reset} Bestzeiten ${scope} zurückgesetzt`);
	} catch (error) {
		showError(error);
	}
});

// Save every challenge so visibility and ordering are validated as one snapshot.
saveChallengeChanges.addEventListener("click", async () => {
	reorderChallengeDraft();
	const active = [...activeChallengeList.children].map((row) => Number(row.dataset.challengeId));
	const inactive = [...inactiveChallengeList.children].map((row) => Number(row.dataset.challengeId));
	try {
		await apiRequest("/api/challenges/activation/change", {
			method: "PUT",
			body: JSON.stringify({
				challenges: [
					...active.map((challenge_id, position) => ({ challenge_id, position, active: true })),
					...inactive.map((challenge_id) => ({ challenge_id, position: -1, active: false })),
				],
			}),
		});
		await loadChallenges();
		setStatus("Challengeänderungen gespeichert");
	} catch (error) {
		showError(error);
	}
});

// Account forms send only the fields the administrator intends to change.
document.getElementById("addAccountForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const username = document.getElementById("newAccountUsername").value.trim();
	const klasse = document.getElementById("newAccountKlasse").value.trim();
	const password = document.getElementById("newAccountPassword").value;
	if (!username || !klasse || !password) return;
	try {
		await apiRequest("/api/accounts", {
			method: "POST",
			body: JSON.stringify({ username, password, klasse }),
		});
		event.target.reset();
		await loadAccounts();
		setStatus("Benutzerkonto erstellt");
	} catch (error) {
		showError(error);
	}
});

document.getElementById("importAccountsForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const form = event.currentTarget;
	try {
		const response = await fetch(window.appUrl("/api/accounts/import-csv"), {
			method: "POST",
			headers: { Authorization: `Bearer ${accessToken}` },
			body: new FormData(form),
		});
		if (!response.ok) {
			const body = await response.json().catch(() => ({}));
			throw new Error(typeof body.detail === "string"
				? body.detail
				: "Die CSV-Datei konnte nicht importiert werden.");
		}

		const downloadUrl = URL.createObjectURL(await response.blob());
		const downloadLink = document.createElement("a");
		downloadLink.href = downloadUrl;
		downloadLink.download = "schueler-zugangsdaten.txt";
		document.body.append(downloadLink);
		downloadLink.click();
		downloadLink.remove();
		window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 0);

		const importedCount = response.headers.get("X-Imported-Count");
		form.reset();
		await loadAccounts();
		setStatus(`${importedCount} Benutzerkonten importiert; Zugangsdaten heruntergeladen`);
	} catch (error) {
		showError(error);
	}
});

document.getElementById("updateAccountForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const accountId = updateAccountSelect.value;
	const username = document.getElementById("updateAccountUsername").value.trim();
	const klasse = document.getElementById("updateAccountKlasse").value.trim();
	const password = document.getElementById("updateAccountPassword").value;
	if (!accountId || !username || !klasse) return;
	const update = { username, klasse };
	if (password) update.password = password;
	try {
		await apiRequest(`/api/accounts/update/${accountId}`, {
			method: "PUT",
			body: JSON.stringify(update),
		});
		await loadAccounts();
		setStatus("Benutzerkonto aktualisiert");
	} catch (error) {
		showError(error);
	}
});

document.getElementById("deleteAccountForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const accountId = deleteAccountSelect.value;
	const account = accounts.find((item) => String(item.id) === accountId);
	if (!account || !window.confirm(`Möchtest du das Benutzerkonto „${account.username}“ wirklich löschen?`)) return;
	try {
		await apiRequest(`/api/accounts/delete/${accountId}`, { method: "DELETE" });
		await loadAccounts();
		setStatus("Benutzerkonto gelöscht");
	} catch (error) {
		showError(error);
	}
});

document.getElementById("deleteAccountsByKlasseForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const klasse = deleteAccountsByKlasseSelect.value;
	if (!klasse) return;
	const matchingCount = accounts.filter((account) => account.klasse === klasse).length;
	if (!window.confirm(
		`Möchtest du wirklich alle ${matchingCount} Benutzerkonten der Klasse „${klasse}“ löschen?`
	)) return;
	try {
		const result = await apiRequest(
			`/api/accounts/delete-by-klasse?klasse=${encodeURIComponent(klasse)}`,
			{ method: "DELETE" },
		);
		await loadAccounts();
		setStatus(`${result.deleted} Benutzerkonten der Klasse „${klasse}“ gelöscht`);
	} catch (error) {
		showError(error);
	}
});

// Exercise forms keep the ordered answer key aligned with tasks in each lesson file.
document.getElementById("addExerciseForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const title = document.getElementById("newExerciseTitle").value.trim();
	const html_filename = document.getElementById("newExerciseFilename").value.trim();
	const solution = readSolutions("newExerciseSolutions");
	const requires_previous = document.getElementById("newExerciseRequiresPrevious").checked;
	if (!title || !html_filename || solution === undefined) return;
	try {
		await apiRequest("/api/exercises", {
			method: "POST",
			body: JSON.stringify({ title, html_filename, solution, requires_previous }),
		});
		event.target.reset();
		setSolutionRows("newExerciseSolutions");
		await loadExercises();
		setStatus("Übung hinzugefügt und keinem Kapitel zugewiesen");
	} catch (error) {
		showError(error);
	}
});

document.getElementById("updateExerciseForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const exerciseId = updateExerciseSelect.value;
	if (!exerciseId) return;
	const title = document.getElementById("updateExerciseTitle").value.trim();
	const html_filename = document.getElementById("updateExerciseFilename").value.trim();
	const solution = readSolutions("updateExerciseSolutions");
	const requires_previous = document.getElementById("updateExerciseRequiresPrevious").checked;
	if (!title || !html_filename || solution === undefined) return;
	const submitButton = event.currentTarget.querySelector('button[type="submit"]');
	const originalLabel = submitButton.textContent;
	submitButton.disabled = true;
	submitButton.textContent = "Wird gespeichert …";
	setStatus("Übung wird gespeichert …");
	try {
		await apiRequest(`/api/exercises/update/${exerciseId}`, {
			method: "PUT",
			body: JSON.stringify({ title, html_filename, solution, requires_previous }),
		});
		await loadExercises();
		setStatus("Übung aktualisiert");
	} catch (error) {
		showError(error);
	} finally {
		submitButton.disabled = false;
		submitButton.textContent = originalLabel;
	}
});

document.getElementById("deleteExerciseForm").addEventListener("submit", async (event) => {
	event.preventDefault();
	const exerciseId = deleteExerciseSelect.value;
	const exercise = exercises.find((item) => String(item.id) === exerciseId);
	if (!exercise || !window.confirm(`Möchtest du die Übung „${exercise.title}“ wirklich löschen?`)) return;
	try {
		await apiRequest(`/api/exercises/delete/${exerciseId}`, { method: "DELETE" });
		await loadExercises();
		setStatus("Übung gelöscht");
	} catch (error) {
		showError(error);
	}
});

// Submit the full chapter order because the API validates a complete snapshot.
saveButton.addEventListener("click", async () => {
	const active = [...activeList.children].map((row) => Number(row.dataset.chapterId));
	const inactive = [...inactiveList.children].map((row) => Number(row.dataset.chapterId));
	const activeIds = new Set(active);
	try {
		await apiRequest("/api/chapters/activation/change", {
			method: "PUT",
			body: JSON.stringify({
				chapters: [
					...active.map((chapter_id, position) => ({ chapter_id, position, active: true })),
					...inactive.map((chapter_id) => ({ chapter_id, position: -1, active: false })),
				],
			}),
		});
		chapters = chapters.map((chapter) => ({
			...chapter,
			active: activeIds.has(chapter.id),
			position: activeIds.has(chapter.id) ? active.indexOf(chapter.id) : -1,
		}));
		savedOrder = chapterOrder();
		renderChapters();
		updateDirtyState();
		statusMessage.textContent = "Kapiteländerungen gespeichert";
	} catch (error) {
		showError(error);
	}
});

window.addEventListener("beforeunload", (event) => {
	if (chapterOrder() !== savedOrder || challengeOrder() !== savedChallengeOrder) {
		event.preventDefault();
		event.returnValue = "";
	}
});

Promise.all([loadChapters(), loadExercises(), loadChallenges(), loadAccounts()]).catch(showError);