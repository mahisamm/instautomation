const admin = require('firebase-admin');
const path = require('path');
const fs = require('fs');

function buildCredential() {
  if (process.env.FIREBASE_PROJECT_ID && process.env.FIREBASE_CLIENT_EMAIL && process.env.FIREBASE_PRIVATE_KEY) {
    return admin.credential.cert({
      projectId: process.env.FIREBASE_PROJECT_ID,
      clientEmail: process.env.FIREBASE_CLIENT_EMAIL,
      privateKey: process.env.FIREBASE_PRIVATE_KEY.replace(/\\n/g, '\n'),
    });
  }

  const keyPath = process.env.GOOGLE_APPLICATION_CREDENTIALS
    || path.join(__dirname, 'firebase-key.json');

  if (fs.existsSync(keyPath)) {
    const serviceAccount = require(path.resolve(keyPath));
    return admin.credential.cert(serviceAccount);
  }

  throw new Error(
    'Firebase credentials missing. Set FIREBASE_PROJECT_ID + FIREBASE_CLIENT_EMAIL + FIREBASE_PRIVATE_KEY, '
    + 'or place service account JSON at config/firebase-key.json, '
    + 'or set GOOGLE_APPLICATION_CREDENTIALS to its path.'
  );
}

if (!admin.apps.length) {
  admin.initializeApp({
    credential: buildCredential(),
    projectId: process.env.FIREBASE_PROJECT_ID,
    storageBucket: process.env.FIREBASE_STORAGE_BUCKET,
  });
}

const db = admin.firestore();
const storage = admin.storage();

module.exports = { admin, db, storage };
