"""
종목 조회 앱 (액티브): 입력한 종목으로 리포트를 그때그때 새로 만든다.

매일 리포트(main.py)와는 따로 동작한다. 기존 수집기(scrapers/)·처리기(processors/)와 리포트 화면(docs/report.html)은
고치지 않고 가져다 쓰기만 하고, 실행(.github/workflows/stock_lookup.yml)·결과 저장(lookup-data 브랜치)·화면(docs/lookup/)은
이 앱만의 것이다. 자세한 내용은 stock_lookup/README.md.
"""
