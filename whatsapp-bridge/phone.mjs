/** Digits only for WhatsApp (E.164 without +). Defaults India +91 for 10-digit numbers. */
export function normalizeWhatsAppRecipient(phone) {
  const value = String(phone || '').trim();
  if (value.startsWith('+') || value.startsWith('00')) {
    const digits = value.replace(/^\+|^00/, '').replace(/\D/g, '');
    return /^[1-9]\d{7,14}$/.test(digits) ? digits : null;
  }
  let digits = value.replace(/\D/g, '');
  if (digits.length === 11 && digits.startsWith('0')) digits = digits.slice(1);
  if (digits.length < 10) return null;
  if (digits.length === 10) return `91${digits}`;
  return digits;
}
