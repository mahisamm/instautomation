const twilio = require('twilio');

const TWILIO_SID = process.env.TWILIO_ACCOUNT_SID;
const TWILIO_TOKEN = process.env.TWILIO_AUTH_TOKEN;
const TWILIO_FROM = process.env.TWILIO_WHATSAPP_NUMBER || process.env.TWILIO_WHATSAPP_FROM;
const CREATOR_TO = process.env.CREATOR_WHATSAPP_NUMBER || process.env.CREATOR_WHATSAPP_TO;

const client = twilio(TWILIO_SID, TWILIO_TOKEN);

function buildApprovalBody(postData) {
  const a = postData.analysis;
  const tags = (a.hashtags || '').slice(0, 120);
  return [
    '*NEW POST READY FOR APPROVAL*',
    '',
    `*Caption:* "${a.caption}"`,
    '',
    `*Hashtags:* ${tags}${tags.length === 120 ? '...' : ''}`,
    '',
    `*Best Time:* ${a.best_time}`,
    `*Content Type:* ${a.content_type}`,
    '',
    '*Reply:*',
    '1) yes — approve & publish',
    '2) no — skip',
    '3) edit <new caption>',
    '4) time <new time>',
  ].join('\n');
}

async function sendApprovalRequest(postId, postData) {
  if (!CREATOR_TO || !TWILIO_FROM) {
    throw new Error('WhatsApp not configured: missing TWILIO_WHATSAPP_NUMBER or CREATOR_WHATSAPP_NUMBER.');
  }
  const message = await client.messages.create({
    body: buildApprovalBody(postData),
    from: TWILIO_FROM,
    to: CREATOR_TO,
    mediaUrl: postData.imageUrl ? [postData.imageUrl] : undefined,
  });
  return { success: true, messageSid: message.sid, timestamp: new Date() };
}

async function sendNotification(phoneNumber, body) {
  return client.messages.create({
    body,
    from: TWILIO_FROM,
    to: phoneNumber || CREATOR_TO,
  });
}

module.exports = { sendApprovalRequest, sendNotification, CREATOR_TO };
