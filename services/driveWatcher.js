const { google } = require('googleapis');
const path = require('path');
const { db } = require('../config/firebase');
const { uploadBuffer } = require('./imageStore');
const { analyzeImage } = require('./imageAnalyzer');
const { sendApprovalRequest } = require('./whatsappService');

const FOLDER_ID = process.env.GDRIVE_FOLDER_ID;
const KEY_FILE = process.env.GOOGLE_APPLICATION_CREDENTIALS || path.join(__dirname, '..', 'config', 'firebase-key.json');
const TICK_MS = parseInt(process.env.DRIVE_TICK_MS || '180000', 10); // 3 min default
const SUPPORTED_MIME = /^image\/(jpeg|jpg|png|webp)$/i;

let drive = null;
let timerHandle = null;
let running = false;

function initDrive() {
  if (drive) return drive;
  const auth = new google.auth.GoogleAuth({
    keyFile: KEY_FILE,
    scopes: ['https://www.googleapis.com/auth/drive.readonly'],
  });
  drive = google.drive({ version: 'v3', auth });
  return drive;
}

async function isAlreadyIngested(fileId) {
  const snap = await db.collection('driveSeen').doc(fileId).get();
  return snap.exists;
}

async function markIngested(fileId, metadata) {
  await db.collection('driveSeen').doc(fileId).set({
    ...metadata,
    ingestedAt: new Date(),
  });
}

async function downloadFile(fileId) {
  const res = await drive.files.get(
    { fileId, alt: 'media' },
    { responseType: 'arraybuffer' }
  );
  return Buffer.from(res.data);
}

async function listNewFiles() {
  const res = await drive.files.list({
    q: `'${FOLDER_ID}' in parents and trashed=false and mimeType contains 'image/'`,
    fields: 'files(id, name, mimeType, createdTime, size)',
    orderBy: 'createdTime asc',
    pageSize: 25,
  });
  return res.data.files || [];
}

async function ingestFile(file) {
  console.log(`[drive] ingesting ${file.name} (${file.id})`);
  const buffer = await downloadFile(file.id);
  const stored = await uploadBuffer(buffer, file.name);
  const analysis = await analyzeImage(stored.url);

  const postRef = db.collection('posts').doc();
  const postId = postRef.id;
  const postData = {
    fileName: file.name,
    source: 'gdrive',
    driveFileId: file.id,
    imageUrl: stored.url,
    cloudinaryPublicId: stored.publicId,
    imageMeta: { bytes: stored.bytes, format: stored.format, width: stored.width, height: stored.height },
    analysis,
    status: 'pending_approval',
    createdAt: new Date(),
    approvalSent: false,
    instagramMediaId: null,
    publishedAt: null,
  };
  await postRef.set(postData);

  try {
    const wa = await sendApprovalRequest(postId, postData);
    await postRef.update({ approvalSent: true, approvalMessageSid: wa.messageSid });
  } catch (err) {
    console.error('[drive] WhatsApp send failed:', err.message);
    await postRef.update({ approvalError: err.message });
  }

  await markIngested(file.id, { name: file.name, mimeType: file.mimeType, postId });
  console.log(`[drive] queued post ${postId} from ${file.name}`);
}

async function tick() {
  if (running) return;
  if (!FOLDER_ID) return;
  running = true;
  try {
    initDrive();
    const files = await listNewFiles();
    for (const f of files) {
      if (!SUPPORTED_MIME.test(f.mimeType)) continue;
      if (await isAlreadyIngested(f.id)) continue;
      try {
        await ingestFile(f);
      } catch (err) {
        console.error(`[drive] ingest failed for ${f.name}:`, err.message);
      }
    }
  } catch (err) {
    console.error('[drive] tick error:', err.message);
  } finally {
    running = false;
  }
}

function start() {
  if (!FOLDER_ID) {
    console.log('[drive] GDRIVE_FOLDER_ID not set — Drive watcher disabled');
    return;
  }
  if (timerHandle) return;
  console.log(`[drive] starting watcher, folder=${FOLDER_ID}, tick=${TICK_MS}ms`);
  tick();
  timerHandle = setInterval(tick, TICK_MS);
}

function stop() {
  if (timerHandle) {
    clearInterval(timerHandle);
    timerHandle = null;
  }
}

module.exports = { start, stop, tick };
