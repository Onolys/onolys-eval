"""Synthetic PDF word layouts and a tiny real PDF writer (no published text)."""


def words(lines):
    return [{"text": text, "x0": x, "x1": x + len(text)*5, "top": y, "bottom": y+10}
            for y, cells in lines for x, text in cells]


def page(label="Emphasize Persuade with", text="Synthetic speech", number="1"):
    return words([(30, [(70, "Page header")]),
                  (75, [(70, "Utt."), (100, "I"), (125, "Content"),
                        (440, "Code"), (520, "Notes")]),
                  (110, [(70, number), (100, "I"), (125, text), (440, label)]),
                  (125, [(125, "continues"), (520, "excluded note")]),
                  (160, [(70, "CCT = 4 SST = 3 PAR = 5 EMP = 5")]),
                  (190, [(70, "Emphasize = 1")]),
                  (760, [(70, "Page footer")])])


def write_pdf(path, body):
    """Tiny real text PDF, generated without a fixture or extra dependency."""
    stream = 'BT /F1 10 Tf ' + ' '.join(f'1 0 0 1 {x} {792-y} Tm ({text}) Tj'
                                      for y, cells in body for x, text in cells) + ' ET'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream'.encode()]
    data = b'%PDF-1.4\n'
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += f'{i} 0 obj\n'.encode() + obj + b'\nendobj\n'
    xref = len(data)
    data += b'xref\n0 6\n0000000000 65535 f \n'
    data += b''.join(f'{o:010d} 00000 n \n'.encode() for o in offsets[1:])
    data += f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()
    path.write_bytes(data)
