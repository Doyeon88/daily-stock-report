"""
안드로이드·윈도우 앱에 넣을 화면 파일을 한 폴더(www)로 모은다. 화면은 웹과 같은 파일을 쓴다.

    python lookup_app/build_web.py lookup_app/mobile/www
    python lookup_app/build_web.py lookup_app/desktop/www

www/
  index.html      -> lookup/index.html로 넘김 (안드로이드 앱은 www/index.html에서 시작)
  lookup/         <- docs/lookup/ (앱 화면)
  report.html     <- docs/report.html (결과 화면, 앱이 ../report.html?d=...로 연다)
  report.js       <- docs/report.js
"""

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, 'docs')
REPORT_FILES = ('report.html', 'report.js')
START_PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=lookup/index.html">
<title>종목 조회</title></head><body><script>location.replace('lookup/index.html');</script></body></html>
"""


def build(target: str) -> None:
    target = os.path.abspath(target)
    # 지우고 다시 만드는 폴더라서 lookup_app 안의 www 폴더만 받는다
    if os.path.basename(target) != 'www' or not target.startswith(os.path.join(ROOT, 'lookup_app') + os.sep):
        raise ValueError(f"target must be a 'www' folder inside lookup_app: {target}")
    if os.path.isdir(target):
        shutil.rmtree(target)
    shutil.copytree(os.path.join(DOCS, 'lookup'), os.path.join(target, 'lookup'))
    for name in REPORT_FILES:
        shutil.copy2(os.path.join(DOCS, name), os.path.join(target, name))
    with open(os.path.join(target, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(START_PAGE)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(sys.argv[1])
    print(f"web files -> {os.path.abspath(sys.argv[1])}")
