import asyncio
import websockets
import uuid

user_id = "ba9d1d16-569e-4ef7-8150-869b49b02610" # Or use an existing UUID from your DB
websocket_url = f"ws://localhost:8000/api/v1/orders/notification/{user_id}"

async def test_websocket():
    async with websockets.connect(websocket_url) as websocket:
        print(f"Connected to WebSocket as user_id={user_id}")

        try:
            # Send a test message (optional, since your server only receives)
            await websocket.send("Hello from test client!")
            print("Message sent!")

            # Wait to keep the connection alive and listen for responses
            while True:
                message = await websocket.recv()
                print(f"Received message: {message}")
        except websockets.exceptions.ConnectionClosed as e:
            print(f"WebSocket closed: {e}")

if __name__ == "__main__":
    asyncio.run(test_websocket())
