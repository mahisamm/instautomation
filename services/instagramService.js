const axios = require('axios');
const { db } = require('../config/firebase');

const IG_USER_ID = process.env.INSTAGRAM_USER_ID || process.env.IG_USER_ID;
const IG_TOKEN = process.env.INSTAGRAM_ACCESS_TOKEN || process.env.IG_LONG_LIVED_TOKEN;
const GRAPH = 'https://graph.facebook.com/v21.0';

async function waitForContainerReady(containerId, maxAttempts = 10, delayMs = 3000) {
  for (let i = 0; i < maxAttempts; i++) {
    const { data } = await axios.get(`${GRAPH}/${containerId}`, {
      params: { fields: 'status_code', access_token: IG_TOKEN },
    });
    if (data.status_code === 'FINISHED') return;
    if (data.status_code === 'ERROR' || data.status_code === 'EXPIRED') {
      throw new Error(`Container ${containerId} status: ${data.status_code}`);
    }
    await new Promise((r) => setTimeout(r, delayMs));
  }
  throw new Error(`Container ${containerId} did not finish processing in time`);
}

async function publishPostToInstagram(postId) {
  if (!IG_USER_ID || !IG_TOKEN) {
    throw new Error('Instagram not configured: missing INSTAGRAM_USER_ID / INSTAGRAM_ACCESS_TOKEN.');
  }

  const postDoc = await db.collection('posts').doc(postId).get();
  if (!postDoc.exists) throw new Error(`Post ${postId} not found`);
  const post = postDoc.data();

  const caption = `${post.analysis.caption}\n\n${post.analysis.hashtags || ''}`.trim();

  const containerRes = await axios.post(`${GRAPH}/${IG_USER_ID}/media`, null, {
    params: { image_url: post.imageUrl, caption, access_token: IG_TOKEN },
  });
  const containerId = containerRes.data.id;

  await waitForContainerReady(containerId);

  const publishRes = await axios.post(`${GRAPH}/${IG_USER_ID}/media_publish`, null, {
    params: { creation_id: containerId, access_token: IG_TOKEN },
  });
  const instagramMediaId = publishRes.data.id;

  let permalink = null;
  try {
    const meta = await axios.get(`${GRAPH}/${instagramMediaId}`, {
      params: { fields: 'permalink', access_token: IG_TOKEN },
    });
    permalink = meta.data.permalink;
  } catch (_) { /* permalink lookup is best-effort */ }

  await db.collection('posts').doc(postId).update({
    status: 'published',
    instagramMediaId,
    instagramPermalink: permalink,
    publishedAt: new Date(),
  });

  return {
    success: true,
    mediaId: instagramMediaId,
    postUrl: permalink || `https://www.instagram.com/`,
  };
}

module.exports = { publishPostToInstagram };
