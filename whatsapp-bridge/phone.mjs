/** Digits only for WhatsApp (E.164 without +). Defaults India +91 for 10-digit numbers. */
export function normalizeWhatsAppRecipient(phone) {
  let digits = String(phone || '').replace(/\D/g, '');
  if (digits.length === 11 && digits.startsWith('0')) digits = digits.slice(1);
  if (digits.length < 10) return null;
  if (digits.length === 10) return `91${digits}`;
  return digits;
}