EXTRACT STRUCTURED RECORDS FROM THE FOLLOWING TEXT.

Message subject: ${subject}
Message from: ${sender}
Message to: ${recipients}
Message timestamp: ${timestamp}
Source file: ${filename}${part}

Quotes must be copied verbatim from the text below, and 'file' must be exactly
"${filename}".
${context}
--- BEGIN ${filename} ---
${chunk}
--- END ${filename} ---

Return a JSON object with these keys: language, gist, participants, events, action_items.
'gist' is one or two sentences in the source language. Return empty arrays where
there is nothing to report.