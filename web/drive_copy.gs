/**
 * PING Intel: keeps Ping's copies of creator reports in Google Drive.
 *
 * It runs as you, so the files belong to you and nobody else sees them until you share the folder.
 * Set up once: add the Drive API under Services, run setup, then Deploy as a web app
 * (Execute as: Me. Who has access: Anyone). Without the key in the log, a request does nothing.
 */
const FOLDER = 'PING Intel - Creator reports';
const KEEP_DAYS = 30;            // YouTube's API rules: 30 days at most for a report that holds titles and comments
const store = PropertiesService.getScriptProperties();

/** Run this once. The log then shows the two things to put in the app's Secrets or give to your team. */
function setup() {
  if (!store.getProperty('key')) store.setProperty('key', Utilities.getUuid() + Utilities.getUuid());
  if (!ScriptApp.getProjectTriggers().some(t => t.getHandlerFunction() === 'deleteOld')) {
    ScriptApp.newTrigger('deleteOld').timeBased().everyDays(1).atHour(3).create();
  }
  Logger.log('Folder: ' + root().getUrl());
  Logger.log('DRIVE_COPY_KEY = "' + store.getProperty('key') + '"');
}

function doPost(e) {
  let r;
  const lock = LockService.getScriptLock();
  try {
    const d = JSON.parse(e.postData.contents);
    const key = store.getProperty('key');
    if (!key || d.key !== key) return answer({ ok: false, error: 'key' });
    lock.waitLock(25000);
    if (d.action === 'save') r = save(d);
    else if (d.action === 'delete') r = { gone: removeWhere((job, x) => job === d.job) };
    else if (d.action === 'forget') r = { gone: removeWhere((job, x) => d.channel && x.channel === d.channel) };
    else if (d.action === 'ping') r = { folder: root().getUrl() };
    else return answer({ ok: false, error: 'action' });
    return answer(Object.assign({ ok: true }, r));
  } catch (err) {
    console.error(err);
    return answer({ ok: false, error: 'script' });
  } finally {
    lock.releaseLock();
  }
}

function answer(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

function root() {
  const id = store.getProperty('folder');
  if (id) {
    try { const f = DriveApp.getFolderById(id); if (!f.isTrashed()) return f; } catch (err) { /* deleted by hand: make a new one */ }
  }
  const f = DriveApp.createFolder(FOLDER);
  store.setProperty('folder', f.getId());
  return f;
}

function save(d) {
  removeWhere((job, x) => job === d.job);                       // a newer download replaces the older copy
  const top = root(), found = top.getFoldersByName(d.email);
  const folder = found.hasNext() ? found.next() : top.createFolder(d.email);
  const file = folder.createFile(Utilities.newBlob(Utilities.base64Decode(d.data), d.kind, d.name));
  store.setProperty('job:' + d.job, JSON.stringify({ id: file.getId(), channel: d.channel || '', made: d.made }));
  return { url: file.getUrl(), folder: top.getUrl() };
}

function removeWhere(test) {
  const all = store.getProperties();
  let n = 0;
  Object.keys(all).filter(k => k.indexOf('job:') === 0).forEach(k => {
    const x = JSON.parse(all[k]);
    if (!test(k.slice(4), x)) return;
    if (remove(x.id)) { store.deleteProperty(k); n++; }
  });
  return n;
}

/** Deletes for good. If the Drive API service wasn't added, the file goes to the bin, which Google empties after 30 days. */
function remove(id) {
  let file;
  try { file = DriveApp.getFileById(id); } catch (err) { return true; }        // already gone
  const parents = file.getParents(), folder = parents.hasNext() ? parents.next() : null;
  try { Drive.Files.remove(id); } catch (err) {
    try { file.setTrashed(true); } catch (err2) { console.error(err2); return false; }      // tried again tomorrow
  }
  if (folder && folder.getId() !== store.getProperty('folder') && !folder.getFiles().hasNext() && !folder.getFolders().hasNext()) folder.setTrashed(true);
  return true;
}

/** Runs every night by itself. */
function deleteOld() {
  const limit = Date.now() - KEEP_DAYS * 86400000;
  removeWhere((job, x) => x.made < limit);
}
