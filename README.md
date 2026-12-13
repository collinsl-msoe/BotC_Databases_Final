# BotC_Databases_Final
## Notes
The python version you are running needs to support tkinter. If you run the application, you will be unable to connect to the database without TailScale, and therefore will be met with errors when clicking on the example query chronicles.
## Running the Application
To run the application, type the following commands into the terminal in order <br>```cd BotC_Databases_Final```<br>```python -m venv .venv``` If you get an error saying python.exe failed to run, attempt ```py -m venv .venv``` instead<br>```.\.venv\Scripts\activate```<br>
```pip install mysql-connector-python```<br>Below is all you need to run after having completed the above for the first time.<br>```python Frontend/botc_gui.py```
## File Structure
Our code is highly condensed and does not fit into the several suggested categories. Our frontend and backend are combined, and our SQL is hosted on Logan's computer, but a ForwardEngineer is available for examination. Our MVP is located as "mvp.py" and has no real frontend. Our current version with a frontend is "botc_gui.py" and is what is run by the commands above.
