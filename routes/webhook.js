const express = require('express');
const twilio = require('twilio');
const { db } = require('../config/firebase');
const { sendNotification } = require('../services/whatsappService');

const router = express.Router();

const validateTwilio = (() => {
  if (process.env.NODE_ENV !== 'production') return (_req, _res, next) => next();
  return twilio.webhook({ validate: true });
})();

router.post(
  '/webhook/whatsapp',
  express.urlencoded({ extended: false }),
  validateTwilio,
  async (req, res) => {
    const twiml = new twilio.twiml.MessagingResponse();
    try {
      const body = (req.body.Body || '').trim();
      const senderNumber = req.body.From;
      const lower = body.toLowerCase();

      console.log(`[webhook] from=${senderNumber} body="${body}"`);

      const pending = await db.collection('posts')
        .where('status', '==', 'pending_approval')
        .orderBy('createdAt', 'desc')
        .limit(1)
        .get();

      if (pending.empty) {
        twiml.message('No pending posts.');
        res.type('text/xml').send(twiml.toString());
        return;
      }

      const postDoc = pending.docs[0];
      const postId = postDoc.id;
      const ref = db.collection('posts').doc(postId);

      let reply;
      if (lower === 'yes' || lower === '1') {
        await ref.update({ status: 'approved', approvedAt: new Date() });
        reply = 'Approved. Will publish shortly.';
      } else if (lower === 'no' || lower === '2') {
        await ref.update({ status: 'rejected', rejectedAt: new Date() });
        reply = 'Skipped.';
      } else if (lower.startsWith('edit ')) {
        const newCaption = body.slice(5).trim();
        await ref.update({ 'analysis.caption': newCaption, status: 'approved', approvedAt: new Date() });
        reply = `Caption updated and approved:\n"${newCaption}"`;
      } else if (lower.startsWith('time ')) {
        const newTime = body.slice(5).trim();
        await ref.update({ 'analysis.best_time': newTime, status: 'approved', approvedAt: new Date() });
        reply = `Time updated to "${newTime}" and approved.`;
      } else {
        reply = 'Unknown reply. Options: yes | no | edit <caption> | time <new time>';
      }

      twiml.message(reply);
      res.type('text/xml').send(twiml.toString());
    } catch (err) {
      console.error('[webhook] error:', err);
      twiml.message(`Error: ${err.message}`);
      res.type('text/xml').send(twiml.toString());
    }
  }
);

router.get('/webhook/whatsapp', (_req, res) => res.sendStatus(200));

module.exports = router;
