import re

INDIAN_STATE_CODES = {
    "AN", "AP", "AR", "AS", "BR", "CG", "CH", "DD", "DL", "DN", "GA", "GJ",
    "HP", "HR", "JH", "JK", "KA", "KL", "LA", "LD", "MH", "ML", "MN", "MP",
    "MZ", "NL", "OD", "PB", "PY", "RJ", "SK", "TN", "TR", "TS", "UK", "UP", "WB"
}

DIGIT_TO_LETTER = {'0': 'O', '1': 'I', '2': 'Z', '5': 'S', '8': 'B', '7': 'T', '4': 'A', '6': 'G'}
LETTER_TO_DIGIT = {'O': '0', 'I': '1', 'Z': '2', 'S': '5', 'B': '8', 'T': '7', 'D': '0', 'Q': '0', 'A': '4', 'G': '6'}

def extract_and_normalize(raw_text: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9]", "", raw_text).upper()
    if not clean or len(clean) < 6:
        return clean

    # Check for BH series substring: \d{2}BH\d{4}[A-Z]{1,2}
    bh_match = re.search(r"([0-9]{2}BH[0-9]{4}[A-Z]{1,2})", clean)
    if bh_match:
        return bh_match.group(1)

    # Check standard Indian plates: Look for state codes
    candidates = []
    for i in range(len(clean) - 6):
        cand_state_raw = clean[i:i+2]
        c1 = DIGIT_TO_LETTER.get(cand_state_raw[0], cand_state_raw[0])
        c2 = DIGIT_TO_LETTER.get(cand_state_raw[1], cand_state_raw[1])
        cand_state = c1 + c2

        if cand_state in INDIAN_STATE_CODES:
            rem = clean[i+2:]
            # Plate length is between 8 and 11
            for l in [10, 9, 11, 8]:
                if len(rem) >= l - 2:
                    sub = cand_state + rem[:l-2]
                    chars = list(sub)
                    last4_start = len(chars) - 4

                    # Disambiguate district code
                    for idx in [2, 3]:
                        if idx < last4_start and chars[idx] in LETTER_TO_DIGIT:
                            chars[idx] = LETTER_TO_DIGIT[chars[idx]]

                    # Disambiguate middle series
                    for idx in range(4, last4_start):
                        if chars[idx] in DIGIT_TO_LETTER:
                            chars[idx] = DIGIT_TO_LETTER[chars[idx]]

                    # Disambiguate last 4 digits
                    for idx in range(last4_start, len(chars)):
                        if chars[idx] in LETTER_TO_DIGIT:
                            chars[idx] = LETTER_TO_DIGIT[chars[idx]]

                    norm = "".join(chars)

                    # Verify last 4 are all digits and state is valid letters
                    if norm[:2].isalpha() and norm[-4:].isdigit():
                        # Validate full regex
                        if re.match(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{1,3}[0-9]{4}$", norm) or re.match(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{1,4}$", norm):
                            candidates.append(norm)

    if candidates:
        # Prefer length 10 or 9
        candidates.sort(key=lambda x: (10 if len(x)==10 else len(x)), reverse=True)
        return candidates[0]

    return clean

test_samples = [
    "INDTN38AB1234",
    "IND TN 38 AB 1234",
    "MARUTISUZUKITN38AB1234",
    "7N47AB9999",
    "KAO5MB4321",
    "22BH4500AB",
    "DL01CAIO01",
    "TN 28 BB 8800",
    "TN38AB1234"
]

for sample in test_samples:
    res = extract_and_normalize(sample)
    print(f"Input: '{sample:<24}' => Extracted: '{res}'")
