"""Verify real neural predictions against the running data_base catalog."""
import json
import os
from urllib.request import ProxyHandler, build_opener

from fastapi.testclient import TestClient

from credit_intent.app import create_app


def main():
    base = os.environ['CREDIT_CATALOG_URL'].rstrip('/')
    with build_opener(ProxyHandler({})).open(base + '/credits/products', timeout=5) as response:
        records = json.load(response)
    expected = {record['id']: record for record in records}
    assert expected, 'database must contain products'
    examples = [
        ('Нужен оборотный кредит 1.5 млн на закупку товара на 12 месяцев', 'working_capital'),
        ('Нужен инвестиционный кредит на покупку производственного станка, 8 млн на 24 месяца', 'investment'),
        ('Нужен овердрафт к расчетному счету до поступления выручки', 'overdraft'),
        ('Хочу рефинансировать действующий кредит из другого банка', 'refinance'),
    ]
    with TestClient(create_app(backend='transformer')) as client:
        assert client.get('/health').json()['backend'] == 'transformer'
        total = 0
        for text, intent in examples:
            response = client.post('/predict', json={'text': text, 'consult': False})
            assert response.status_code == 200, response.text
            result = response.json()
            assert result['intent'] == intent, (intent, result['intent'])
            if intent == 'working_capital':
                assert result['slots']['amount'] == 1500000
                assert result['slots']['term_months'] == 12
            if intent == 'investment':
                assert result['slots']['amount'] == 8000000
                assert result['slots']['term_months'] == 24
            catalog = result['catalog']
            assert catalog['status'] == 'ok', (intent, catalog['status'])
            assert catalog['is_credit_decision'] is False
            assert catalog['products']
            for product in catalog['products']:
                assert product == expected[product['id']], 'product terms must be exact database values'
                amount = result['slots']['amount']
                term = result['slots']['term_months']
                if amount is not None:
                    assert product['min_amount'] <= amount <= product['max_amount']
                if term is not None:
                    assert product['min_term_months'] <= term <= product['max_term_months']
                total += 1
            print(intent, 'database products:', ', '.join(p['slug'] for p in catalog['products']))
    print(f'NEURAL DATABASE INTEGRATION PASSED: {len(examples)} requests, {total} product records')


if __name__ == '__main__':
    main()
