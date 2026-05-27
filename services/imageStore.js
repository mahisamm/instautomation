const cloudinary = require('cloudinary').v2;

const CLOUD_NAME = process.env.CLOUDINARY_CLOUD_NAME;
const API_KEY = process.env.CLOUDINARY_API_KEY;
const API_SECRET = process.env.CLOUDINARY_API_SECRET;

if (CLOUD_NAME && API_KEY && API_SECRET) {
  cloudinary.config({
    cloud_name: CLOUD_NAME,
    api_key: API_KEY,
    api_secret: API_SECRET,
    secure: true,
  });
}

function uploadBuffer(buffer, originalName) {
  if (!CLOUD_NAME || !API_KEY || !API_SECRET) {
    return Promise.reject(new Error('Cloudinary not configured. Set CLOUDINARY_CLOUD_NAME / API_KEY / API_SECRET in .env'));
  }
  const safeName = originalName.replace(/[^\w.\-]/g, '_').replace(/\.[^.]+$/, '');
  const publicId = `instagram-automation/${Date.now()}-${safeName}`;
  return new Promise((resolve, reject) => {
    const stream = cloudinary.uploader.upload_stream(
      { public_id: publicId, resource_type: 'image', overwrite: false },
      (err, result) => {
        if (err) return reject(err);
        const igUrl = result.secure_url.replace(
          '/image/upload/',
          '/image/upload/f_jpg,q_auto:good,c_limit,w_1440/'
        );
        resolve({
          url: igUrl,
          rawUrl: result.secure_url,
          publicId: result.public_id,
          bytes: result.bytes,
          format: result.format,
          width: result.width,
          height: result.height,
        });
      }
    );
    stream.end(buffer);
  });
}

module.exports = { uploadBuffer };
