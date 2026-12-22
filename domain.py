PRODUCTS = [
    (1, "Baião de dois", "Arroz com feijão de corda, carne de sol, queijo coalho e temperos regionais.", "Pratos principais", 3290),
    (2, "Carne de sol com macaxeira", "Carne de sol grelhada, macaxeira cozida e manteiga de garrafa.", "Pratos principais", 4490),
    (3, "Escondidinho de carne seca", "Purê de macaxeira cremoso com carne seca desfiada.", "Pratos principais", 3690),
    (4, "Suco de cajá", "Suco de cajá refrescante, com sabor marcante da fruta.", "Bebidas", 1290),
]
UNITS = [("F01", "Raízes do Nordeste")]

def totals(subtotal: int) -> dict:
    discount = subtotal // 10 if subtotal >= 10000 else 0
    return {"subtotal": subtotal, "discount": discount, "total": subtotal - discount}

def payment_mock(scenario: str) -> str:
    return {"APROVADO": "CONFIRMADO", "RECUSADO": "RECUSADO", "TIMEOUT": "TIMEOUT"}[scenario]
