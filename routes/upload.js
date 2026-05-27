const express = require('express');
const multer = require('multer');
const { db } = require('../config/firebase');
const { uploadBuffer } = require('../services/imageStore');
const { analyzeImage } = require('../services/imageAnalyzer');
const { sendApprovalRequest } = require('../services/whatsappService');

const router = express.Router();
const upload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: 50 * 1024 * 1024 },
});

router.post('/upload', upload.single('image'), async (req, res) => {
  try {
    if (!req.file) return res.status(400).json({ error: 'No image provided (field name: image)' });

    const stored = await uploadBuffer(req.file.buffer, req.file.originalname);
    const analysis = await analyzeImage(stored.url);

    const postRef = db.collection('posts').doc();
    const postId = postRef.id;

    const postData = {
      fileName: req.file.originalname,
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
      console.error('[upload] WhatsApp send failed:', err.message);
      await postRef.update({ approvalError: err.message });
    }

    res.json({
      success: true,
      postId,
      imageUrl: stored.url,
      preview: {
        caption: analysis.caption,
        hashtags: analysis.hashtags,
        best_time: analysis.best_time,
        content_type: analysis.content_type,
      },
    });
  } catch (err) {
    console.error('[upload] error:', err);
    res.status(500).json({ error: err.message });
  }
});

module.exports = router;
