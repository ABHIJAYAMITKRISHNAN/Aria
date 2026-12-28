// "RETURN_REQUEST" -> "Return request"
export const label = (v) => String(v ?? '').replaceAll('_', ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase())
