const { db } = require('../config/firebase');
const { publishPostToInstagram } = require('./instagramService');
const { sendNotification, CREATOR_TO } = require('./whatsappService');

const TICK_MS = parseInt(process.env.SCHEDULER_TICK_MS || '300000', 10); // 5 min default
let timerHandle = null;
let running = false;

async function checkAndPublishPosts() {
  if (running) return;
  running = true;
  try {
    const snap = await db.collection('posts').where('status', '==', 'approved').get();
    if (snap.empty) return;

    for (const doc of snap.docs) {
      const postId = doc.id;
      console.log(`[scheduler] publishing post ${postId}`);
      await db.collection('posts').doc(postId).update({ status: 'publishing' });
      try {
        const result = await publishPostToInstagram(postId);
        await sendNotification(CREATOR_TO, `Post published.\n${result.postUrl}`);
      } catch (err) {
        console.error(`[scheduler] publish failed for ${postId}:`, err.response?.data || err.message);
        await db.collection('posts').doc(postId).update({
          status: 'publish_failed',
          lastError: err.response?.data?.error?.message || err.message,
        });
        await sendNotification(CREATOR_TO, `Publish failed for post ${postId}: ${err.message}`);
      }
    }
  } catch (err) {
    console.error('[scheduler] tick error:', err.message);
  } finally {
    running = false;
  }
}

function start() {
  if (timerHandle) return;
  console.log(`[scheduler] starting, tick = ${TICK_MS}ms`);
  checkAndPublishPosts();
  timerHandle = setInterval(checkAndPublishPosts, TICK_MS);
}

function stop() {
  if (timerHandle) {
    clearInterval(timerHandle);
    timerHandle = null;
  }
}

module.exports = { start, stop, checkAndPublishPosts };
