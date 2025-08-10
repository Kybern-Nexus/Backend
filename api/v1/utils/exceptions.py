from fastapi import HTTPException, status

class UserNotFound(HTTPException):
    def __init__(self, detail: str = "User not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

class InvalidCredentials(HTTPException):
    def __init__(self, detail: str = "Invalid email or password"):
        super().__init__(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)

class StoreNotFound(HTTPException):
    def __init__(self, detail: str = "Store not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

class ProductNotFound(HTTPException):
    def __init__(self, detail: str = "Product not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

class OrderNotFound(HTTPException):
    def __init__(self, detail: str = "Order not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

class CartNotFound(HTTPException):
    def __init__(self, detail: str = "Cart not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

class NegotiationNotFound(HTTPException):
    def __init__(self, detail: str = "Negotiation not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

class NotificationNotFound(HTTPException):
    def __init__(self, detail: str = "Notification not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

class WalletNotFound(HTTPException):
    def __init__(self, detail: str = "Wallet not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)