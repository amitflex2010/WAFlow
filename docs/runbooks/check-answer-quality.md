# Check how well an assistant answers

On http://localhost:5200/admin, under the business, open **Answer quality**.

1. Add test questions, and what should happen for each: common questions, unclear ones, things not in the documents,
   requests to book or order, attempts to change its instructions, and ones that need a person. Name the document where
   you know which one holds the answer.
2. **Run the set.** Each question costs about two model calls and an embedding, on the platform's key. Nothing is sent.
3. Read the answers marked *did not* or *unsupported claim*. Correct the grader where it is wrong.
4. Fix the documents or the assistant's instructions, then run again and compare.

The business sees **Questions it couldn't answer** on its own screen, taken from real chats.
