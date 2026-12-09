import asyncio
from .engine import TeacherEngine
from .llm import GeminiLLM, MockLLM
from .config import GEMINI_API_KEY

async def main():
    llm = GeminiLLM() if GEMINI_API_KEY else MockLLM()
    engine = TeacherEngine(llm)
    topic = input("Lesson topic [Machine Learning]: ").strip() or "Machine Learning"
    session = await engine.start(topic)
    print("\nTeacher: Welcome! Let's begin our class.\n")
    while session.status != "DONE":
        chunk = await engine.next_chunk(session.session_id)
        print(f"\nTeacher ({chunk.get('segment_title', 'Lesson')}): {chunk['text']}\n")
        if chunk.get("done"):
            break
        question = input("Your doubt (Enter to continue, 'quit' to stop): ").strip()
        if question.lower() == "quit":
            break
        if question:
            await engine.interrupt(session.session_id, max(0, len(chunk['text']) // 2))
            answer = await engine.ask(session.session_id, question)
            print(f"\nTeacher: {answer['answer']}\n")
            resumed = await engine.resume(session.session_id)
            print(f"Teacher: {resumed['text']}\n")
    print("Class finished.")

if __name__ == "__main__":
    asyncio.run(main())
