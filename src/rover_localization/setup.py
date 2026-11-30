from setuptools import setup
setup(name='rover_localization', version='0.1.0', packages=['rover_localization'],
      data_files=[('share/ament_index/resource_index/packages', ['resource/rover_localization']),
                  ('share/rover_localization', ['package.xml'])],
      install_requires=['setuptools', 'numpy'], license='Apache-2.0',
      entry_points={'console_scripts': ['ekf_8d = rover_localization.node:main']})
